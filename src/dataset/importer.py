"""Manual dataset import workflow (upload -> preview -> map -> validate -> import).

Imports run in ONE transaction. STRICT mode rolls everything back if any
row is invalid; VALID_ROWS_ONLY imports the valid rows and records the rest
in DATASET_IMPORT_ERRORS. A PRE_IMPORT backup is always taken first, so an
import can also be undone through the normal recovery workflow.
"""
import logging
import time

import oracledb

from config import Config
from src.backup.service import create_backup
from src.database import table_registry as reg
from src.database.binds import input_sizes
from src.database.errors import AppError, map_oracle_error
from src.database.pool import execute, get_connection, insert_returning, query_all, query_one, query_value
from src.dataset import mapper, preview, storage, validator
from src.monitoring.audit import log_audit, sanitize

log = logging.getLogger(__name__)
IMPORT_TARGETS = list(reg.TABLE_ORDER)
BATCH = 1000
MAX_STORED_ERRORS = 1000


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
def upload(file_storage, source_name, sheet, user):
    meta = storage.save_upload(file_storage)
    try:
        info = validator.check_file(meta["path"], meta["ext"])
        if info["detected_type"] == "XLSX":
            sheets = preview.sheet_names(meta["path"])
            if sheet and sheet not in sheets:
                raise AppError("VALIDATION_ERROR", f"Sheet '{sheet}' not found. Available: {', '.join(sheets)}", 422)
            sheet = sheet or (sheets[0] if sheets else None)
        else:
            sheet = None
        df = preview.read_dataframe(meta["path"], info["detected_type"], info["encoding"], info["delimiter"], sheet)
        if len(df.columns) == 0 or len(df) == 0:
            raise AppError("EMPTY_DATASET", "The dataset has no data rows.", 422)
        if len(df) > Config.MAX_IMPORT_ROWS:
            raise AppError("TOO_MANY_ROWS", f"Datasets are limited to {Config.MAX_IMPORT_ROWS} rows.", 422)
        dup = query_one("SELECT file_id FROM dataset_files WHERE sha256 = :h AND status <> 'DELETED'",
                        {"h": meta["sha256"]})
        if dup:
            raise AppError("DUPLICATE_FILE", f"This exact file was already uploaded (file #{dup['file_id']}).", 409,
                           extra={"file_id": dup["file_id"]})
        with get_connection("APP:dataset") as conn:
            file_id = insert_returning(
                """INSERT INTO dataset_files (original_filename, stored_filename, file_ext, detected_type, encoding,
                                              delimiter, file_size_bytes, sha256, source_name, sheet_name,
                                              row_count, column_count, uploaded_by)
                   VALUES (:o, :s, :e, :d, :enc, :dl, :sz, :h, :src, :sh, :rc, :cc, :u)
                   RETURNING file_id INTO :new_id""",
                {"o": meta["display_name"], "s": meta["stored_filename"], "e": meta["ext"],
                 "d": info["detected_type"], "enc": info["encoding"], "dl": info["delimiter"], "sz": meta["size"],
                 "h": meta["sha256"], "src": (source_name or "").strip()[:100] or None, "sh": sheet,
                 "rc": int(len(df)), "cc": int(len(df.columns)), "u": user["admin_id"]}, conn)
            conn.commit()
    except Exception:
        storage.delete_file(meta["stored_filename"])
        raise
    log_audit(user, "DATASET_UPLOAD", "SUCCESS", target_table="DATASET_FILES", target_id=file_id,
              details=f"{meta['display_name']} rows={len(df)} size={meta['size']}")
    return {"file_id": file_id, **get_preview(file_id)}


def _file(file_id):
    f = query_one("SELECT * FROM dataset_files WHERE file_id = :f", {"f": int(file_id)})
    if not f:
        raise AppError("NOT_FOUND", "Dataset file not found.", 404)
    if f["status"] == "DELETED":
        raise AppError("NOT_AVAILABLE", "This dataset file was deleted.", 410)
    return f


def _load_df(f, max_rows=None):
    path = storage.resolve(f["stored_filename"])
    if not path.exists():
        raise AppError("MISSING", "The uploaded file is missing from storage.", 410)
    return preview.read_dataframe(path, f["detected_type"], f["encoding"], f["delimiter"], f["sheet_name"], max_rows)


def list_files():
    return query_all("""SELECT f.file_id, f.original_filename, f.source_name, f.file_ext, f.detected_type,
                               f.file_size_bytes, f.row_count, f.column_count, f.status, f.uploaded_at,
                               a.username AS uploaded_by,
                               (SELECT COUNT(*) FROM dataset_imports i WHERE i.file_id = f.file_id
                                   AND i.status IN ('SUCCESS','PARTIAL')) AS successful_imports
                          FROM dataset_files f JOIN admin_users a ON a.admin_id = f.uploaded_by
                         WHERE f.status <> 'DELETED' ORDER BY f.file_id DESC""")


def get_preview(file_id):
    f = _file(file_id)
    df = _load_df(f)
    prof = preview.profile(df)
    samples = {c: df[c].head(20).tolist() for c in df.columns}
    return {"file": {"file_id": f["file_id"], "original_filename": f["original_filename"],
                     "source_name": f["source_name"], "file_size_bytes": f["file_size_bytes"],
                     "detected_type": f["detected_type"], "encoding": f["encoding"], "delimiter": f["delimiter"],
                     "sheet_name": f["sheet_name"], "sha256": f["sha256"], "uploaded_at": f["uploaded_at"]},
            "profile": prof,
            # Which Oracle table this file fits best, so a performance dataset is not imported into STUDENTS.
            "target_fit": mapper.target_fit(list(df.columns), IMPORT_TARGETS, samples)}


def delete_file(file_id, user):
    f = _file(file_id)
    running = query_value("SELECT COUNT(*) FROM dataset_imports WHERE file_id = :f AND status = 'IMPORTING'",
                          {"f": int(file_id)})
    if running:
        raise AppError("INVALID_STATE", "An import of this file is running.", 409)
    storage.delete_file(f["stored_filename"])
    execute("UPDATE dataset_files SET status = 'DELETED' WHERE file_id = :f", {"f": int(file_id)})
    log_audit(user, "DATASET_FILE_DELETE", "SUCCESS", target_table="DATASET_FILES", target_id=file_id,
              details="file removed from storage; imported Oracle rows and history are kept")
    return {"file_id": int(file_id), "status": "DELETED"}


# ---------------------------------------------------------------------------
# Mapping
# ---------------------------------------------------------------------------
def targets():
    return [{"table": t, "label": reg.TABLES[t]["label"], "columns": mapper.target_columns(t),
             "required": validator.required_columns(t)} for t in IMPORT_TARGETS]


def _import(import_id):
    imp = query_one("SELECT * FROM dataset_imports WHERE import_id = :i", {"i": int(import_id)})
    if not imp:
        raise AppError("NOT_FOUND", "Import not found.", 404)
    return imp


def _mappings(import_id):
    return query_all("""SELECT source_column, target_column, transform, confidence, is_user_modified
                          FROM dataset_column_mappings WHERE import_id = :i ORDER BY mapping_id""",
                     {"i": int(import_id)})


def _save_mappings(conn, import_id, mappings):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM dataset_column_mappings WHERE import_id = :i", {"i": import_id})
        cur.executemany("""INSERT INTO dataset_column_mappings (import_id, source_column, target_column, transform,
                                                                confidence, is_user_modified)
                           VALUES (:1, :2, :3, :4, :5, :6)""",
                        [(import_id, m["source_column"][:128], m.get("target_column"), m.get("transform", "NONE"),
                          m.get("confidence"), m.get("is_user_modified", "N")) for m in mappings])


def suggest_mapping(file_id, target_table, date_order, user):
    f = _file(file_id)
    table, _ = reg.get_table(target_table)
    if date_order not in ("YMD", "DMY", "MDY"):
        raise AppError("VALIDATION_ERROR", "date_order must be YMD, DMY or MDY.", 422)
    df = _load_df(f, max_rows=50)
    samples = {c: df[c].tolist()[:20] for c in df.columns}
    suggestions = mapper.suggest(list(df.columns), table, samples)
    try:
        with get_connection("APP:dataset") as conn:
            with conn.cursor() as cur:
                cur.execute("""DELETE FROM dataset_column_mappings WHERE import_id IN
                                 (SELECT import_id FROM dataset_imports WHERE file_id = :f AND status = 'DRAFT')""",
                            {"f": f["file_id"]})
                cur.execute("""DELETE FROM dataset_import_errors WHERE import_id IN
                                 (SELECT import_id FROM dataset_imports WHERE file_id = :f AND status = 'DRAFT')""",
                            {"f": f["file_id"]})
                cur.execute("""UPDATE dataset_imports SET status = 'FAILED', error_message = 'Superseded draft'
                                WHERE file_id = :f AND status = 'DRAFT'""", {"f": f["file_id"]})
            import_id = insert_returning(
                """INSERT INTO dataset_imports (file_id, target_table, date_order, status, total_rows, imported_by)
                   VALUES (:f, :t, :d, 'DRAFT', :n, :u) RETURNING import_id INTO :new_id""",
                {"f": f["file_id"], "t": table, "d": date_order, "n": f["row_count"], "u": user["admin_id"]}, conn)
            _save_mappings(conn, import_id, suggestions)
            conn.commit()
    except oracledb.Error as exc:
        raise map_oracle_error(exc) from exc
    return get_import(import_id)


def update_mapping(import_id, mappings, date_order, user):
    imp = _import(import_id)
    if imp["status"] not in ("DRAFT", "VALIDATED"):
        raise AppError("INVALID_STATE", "Mappings can only be changed before the import runs.", 409)
    current = {m["source_column"]: m for m in _mappings(import_id)}
    clean = []
    for m in mappings or []:
        src = m.get("source_column")
        if src not in current:
            raise AppError("VALIDATION_ERROR", f"Unknown source column '{src}'.", 422)
        tgt = (m.get("target_column") or "").upper() or None
        tr = (m.get("transform") or "NONE").upper()
        changed = tgt != current[src]["target_column"] or tr != current[src]["transform"]
        clean.append({"source_column": src, "target_column": tgt, "transform": tr,
                      "confidence": current[src]["confidence"],
                      "is_user_modified": "Y" if changed or current[src]["is_user_modified"] == "Y" else "N"})
    missing = set(current) - {m["source_column"] for m in clean}
    clean += [current[s] for s in missing]
    validator.validate_mappings(imp["target_table"], clean)
    if date_order and date_order not in ("YMD", "DMY", "MDY"):
        raise AppError("VALIDATION_ERROR", "date_order must be YMD, DMY or MDY.", 422)
    try:
        with get_connection("APP:dataset") as conn:
            _save_mappings(conn, int(import_id), clean)
            with conn.cursor() as cur:
                cur.execute("""UPDATE dataset_imports SET status = 'DRAFT', date_order = NVL(:d, date_order)
                                WHERE import_id = :i""", {"d": date_order, "i": int(import_id)})
            conn.commit()
    except oracledb.Error as exc:
        raise map_oracle_error(exc) from exc
    log_audit(user, "DATASET_MAPPING", "SUCCESS", target_table="DATASET_IMPORTS", target_id=import_id)
    return get_import(import_id)


def get_import(import_id):
    imp = _import(import_id)
    maps = _mappings(import_id)
    f = query_one("SELECT file_id, original_filename, source_name, row_count, status FROM dataset_files WHERE file_id = :f",
                  {"f": imp["file_id"]})
    return {"import": imp, "file": f, "mappings": maps,
            "compatibility": validator.compatibility(imp["target_table"], maps),
            "target_columns": mapper.target_columns(imp["target_table"])}


# ---------------------------------------------------------------------------
# Validation and import
# ---------------------------------------------------------------------------
def _run_validation(imp, conn):
    f = _file(imp["file_id"])
    df = _load_df(f)
    maps = _mappings(imp["import_id"])
    validator.validate_mappings(imp["target_table"], maps)
    comp = validator.compatibility(imp["target_table"], maps)
    if comp["status"] == "INCOMPATIBLE":
        raise AppError("INCOMPATIBLE_DATASET", comp["message"], 422, extra={"missing_required": comp["missing_required"]})
    refs = validator.load_reference_data(conn, imp["target_table"])
    valid, errors, dup_db = validator.validate_rows(df, maps, imp["target_table"], refs, imp["import_id"],
                                                    imp["date_order"])
    return df, valid, errors, dup_db


def _store_errors(conn, import_id, errors):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM dataset_import_errors WHERE import_id = :i", {"i": import_id})
        if errors:
            cur.executemany("""INSERT INTO dataset_import_errors (import_id, source_row_no, column_name, error_code,
                                                                  error_message, raw_value)
                               VALUES (:1, :2, :3, :4, :5, :6)""",
                            [(import_id, e["row"], (e["column"] or "")[:128] or None, e["code"][:30],
                              e["message"][:500], e["raw"]) for e in errors[:MAX_STORED_ERRORS]])


def _summarize(errors):
    by_code = {}
    for e in errors:
        by_code[e["code"]] = by_code.get(e["code"], 0) + 1
    return by_code


def validate_import(import_id, user):
    imp = _import(import_id)
    if imp["status"] not in ("DRAFT", "VALIDATED"):
        raise AppError("INVALID_STATE", f"Import is {imp['status']}.", 409)
    with get_connection("APP:dataset") as conn:
        df, valid, errors, dup_db = _run_validation(imp, conn)
        _store_errors(conn, imp["import_id"], errors)
        error_rows = len({e["row"] for e in errors})
        with conn.cursor() as cur:
            cur.execute("""UPDATE dataset_imports SET status = 'VALIDATED', total_rows = :t, valid_rows = :v,
                                  error_rows = :e, skipped_duplicates = :d WHERE import_id = :i""",
                        {"t": len(df), "v": len(valid), "e": error_rows, "d": dup_db, "i": imp["import_id"]})
        conn.commit()
    log_audit(user, "DATASET_VALIDATE", "SUCCESS", target_table="DATASET_IMPORTS", target_id=import_id,
              details=f"valid={len(valid)} errors={len(errors)}")
    return {"import_id": int(import_id), "total_rows": len(df), "valid_rows": len(valid), "error_rows": error_rows,
            "duplicates_in_db": dup_db, "errors_by_code": _summarize(errors), "errors": errors[:200],
            "can_import_strict": error_rows == 0 and len(valid) > 0, "can_import_valid_only": len(valid) > 0}


def execute_import(import_id, mode, confirm, user):
    if confirm is not True:
        raise AppError("CONFIRMATION_REQUIRED", "Import requires explicit confirmation.", 422)
    if mode not in ("STRICT", "VALID_ROWS_ONLY"):
        raise AppError("VALIDATION_ERROR", "mode must be STRICT or VALID_ROWS_ONLY.", 422)
    imp = _import(import_id)
    if imp["status"] != "VALIDATED":
        raise AppError("INVALID_STATE", "Validate the import before running it.", 409)
    import_id = int(import_id)
    table = imp["target_table"]

    try:
        execute("""UPDATE dataset_imports SET status = 'IMPORTING', import_mode = :m, started_at = SYSTIMESTAMP
                    WHERE import_id = :i AND status = 'VALIDATED'""", {"m": mode, "i": import_id})
    except AppError as err:
        if err.code == "DUPLICATE":
            raise AppError("IMPORT_IN_PROGRESS", "Another dataset import is running.", 409)
        raise

    started = time.perf_counter()
    try:
        backup = create_backup("PRE_IMPORT", user, f"Before dataset import #{import_id}")
        execute("UPDATE dataset_imports SET pre_import_backup_id = :b WHERE import_id = :i",
                {"b": backup["job_id"], "i": import_id})
    except AppError as err:
        execute("""UPDATE dataset_imports SET status = 'FAILED', finished_at = SYSTIMESTAMP, error_message = :e
                    WHERE import_id = :i""", {"e": "Pre-import backup failed: " + err.message, "i": import_id})
        raise AppError("IMPORT_FAILED", "The safety backup before import failed, so nothing was imported.", 500)

    inserted, final_status, err_msg = 0, None, None
    try:
        with get_connection(f"IMPORT:{import_id}") as conn:
            df, valid, errors, dup_db = _run_validation(imp, conn)
            error_rows = len({e["row"] for e in errors})
            if mode == "STRICT" and errors:
                final_status = "ROLLED_BACK"
                err_msg = f"{error_rows} invalid row(s); STRICT mode imports nothing."
            elif not valid:
                final_status = "FAILED"
                err_msg = "No valid rows to import."
            else:
                cols = list(valid[0].keys())   # every valid record has the same keys
                sql = (f"INSERT INTO {table} ({', '.join(cols)}) "
                       f"VALUES ({', '.join(':%d' % (i + 1) for i in range(len(cols)))})")
                with conn.cursor() as cur:
                    for i in range(0, len(valid), BATCH):
                        batch = valid[i:i + BATCH]
                        cur.setinputsizes(*input_sizes(table, cols))
                        cur.executemany(sql, [tuple(r.get(c) for c in cols) for r in batch], batcherrors=True)
                        batch_errors = cur.getbatcherrors()
                        for be in batch_errors:
                            row_idx = i + be.offset
                            errors.append({"row": 0, "column": None, "code": "ORA_ERROR",
                                           "message": f"Valid row #{row_idx + 1}: {be.message[:400]}", "raw": None})
                        inserted += len(batch) - len(batch_errors)
                ora_errors = [e for e in errors if e["code"] == "ORA_ERROR"]
                if ora_errors and mode == "STRICT":
                    conn.rollback()
                    inserted = 0
                    final_status, err_msg = "ROLLED_BACK", f"{len(ora_errors)} row(s) rejected by Oracle; rolled back."
                else:
                    final_status = "SUCCESS" if not errors else "PARTIAL"
            _store_errors(conn, import_id, errors)
            duration = int((time.perf_counter() - started) * 1000)
            with conn.cursor() as cur:
                cur.execute("""UPDATE dataset_imports SET status = :s, inserted_rows = :n, error_rows = :e,
                                      skipped_duplicates = :d, valid_rows = :v, finished_at = SYSTIMESTAMP,
                                      duration_ms = :ms, error_message = :msg WHERE import_id = :i""",
                            {"s": final_status, "n": inserted, "e": error_rows, "d": dup_db, "v": len(valid),
                             "ms": duration, "msg": err_msg, "i": import_id})
                if final_status in ("SUCCESS", "PARTIAL"):
                    cur.execute("UPDATE dataset_files SET status = 'IMPORTED' WHERE file_id = :f",
                                {"f": imp["file_id"]})
            conn.commit()   # imported rows + errors + status are committed together
    except Exception as exc:
        err = map_oracle_error(exc) if isinstance(exc, oracledb.Error) else \
            exc if isinstance(exc, AppError) else AppError("IMPORT_FAILED", f"{type(exc).__name__}", 500)
        if not isinstance(exc, (oracledb.Error, AppError)):
            log.exception("Import crashed")
        execute("""UPDATE dataset_imports SET status = 'ROLLED_BACK', inserted_rows = 0, finished_at = SYSTIMESTAMP,
                          error_message = :e WHERE import_id = :i""",
                {"e": sanitize(f"{err.code}: {err.message}", 1000), "i": import_id})
        log_audit(user, "DATASET_IMPORT", "FAILED", target_table=table, target_id=import_id, details=err.code)
        raise AppError("IMPORT_FAILED", f"Import failed and was rolled back: {err.message}", err.status)

    log_audit(user, "DATASET_IMPORT", "SUCCESS" if final_status in ("SUCCESS", "PARTIAL") else "FAILED",
              target_table=table, target_id=import_id, affected_rows=inserted, duration_ms=duration,
              details=f"mode={mode} status={final_status}")
    return {"import_id": import_id, "status": final_status, "inserted_rows": inserted, "error_rows": error_rows,
            "duplicates_in_db": dup_db, "pre_import_backup_id": backup["job_id"], "duration_ms": duration,
            "message": err_msg or f"{inserted} row(s) imported into {table}."}


# ---------------------------------------------------------------------------
# History, errors, records, revert
# ---------------------------------------------------------------------------
def list_imports(page=1, size=25):
    page, size = max(1, int(page)), max(1, min(100, int(size)))
    total = query_value("SELECT COUNT(*) FROM dataset_imports WHERE status <> 'DRAFT'")
    rows = query_all("""SELECT i.import_id, i.file_id, f.original_filename, f.source_name, i.target_table, i.import_mode,
                               i.status, i.total_rows, i.valid_rows, i.inserted_rows, i.skipped_duplicates, i.error_rows,
                               i.pre_import_backup_id, i.started_at, i.finished_at, i.duration_ms, i.error_message,
                               i.created_at, a.username AS imported_by
                          FROM dataset_imports i JOIN dataset_files f ON f.file_id = i.file_id
                          JOIN admin_users a ON a.admin_id = i.imported_by
                         WHERE i.status <> 'DRAFT'
                         ORDER BY i.import_id DESC OFFSET :off ROWS FETCH NEXT :lim ROWS ONLY""",
                     {"off": (page - 1) * size, "lim": size})
    return {"page": page, "size": size, "total": int(total or 0), "rows": rows}


def list_errors(import_id, page=1, size=50):
    _import(import_id)
    page, size = max(1, int(page)), max(1, min(200, int(size)))
    total = query_value("SELECT COUNT(*) FROM dataset_import_errors WHERE import_id = :i", {"i": int(import_id)})
    rows = query_all("""SELECT source_row_no, column_name, error_code, error_message, raw_value
                          FROM dataset_import_errors WHERE import_id = :i ORDER BY source_row_no, error_id
                         OFFSET :off ROWS FETCH NEXT :lim ROWS ONLY""",
                     {"i": int(import_id), "off": (page - 1) * size, "lim": size})
    return {"page": page, "size": size, "total": int(total or 0), "rows": rows,
            "note": f"At most {MAX_STORED_ERRORS} errors are stored per import."}


def import_records(import_id, page=1, size=20):
    from src.database.repository import list_rows
    imp = _import(import_id)
    return list_rows(imp["target_table"], page, size, import_id=int(import_id))


def revert_preview(import_id):
    imp = _import(import_id)
    table = imp["target_table"]
    if imp["status"] not in ("SUCCESS", "PARTIAL"):
        raise AppError("INVALID_STATE", "Only successful imports can be reverted.", 409)
    rows_now = query_value(f"SELECT COUNT(*) FROM {table} WHERE source_import_id = :i", {"i": int(import_id)})
    dependents = {}
    pk = reg.TABLES[table]["pk"]
    fk_cols = {"DEPARTMENTS": "dept_id", "TEACHERS": "teacher_id", "STUDENTS": "student_id", "COURSES": "course_id"}
    if table in fk_cols:
        for child in reg.CHILDREN[table]:
            n = query_value(f"""SELECT COUNT(*) FROM {child} WHERE {fk_cols[table]} IN
                                 (SELECT {pk} FROM {table} WHERE source_import_id = :i)""", {"i": int(import_id)})
            if n:
                dependents[child] = int(n)
    return {"import_id": int(import_id), "table": table, "rows_to_delete": int(rows_now or 0),
            "dependents": dependents, "can_revert": not dependents and bool(rows_now),
            "confirm_text_required": f"DELETE IMPORT {int(import_id)}",
            "note": "Dependent rows are never deleted automatically (no cascade)." if dependents else None}


def revert(import_id, confirm_text, user):
    info = revert_preview(import_id)
    if (confirm_text or "").strip() != info["confirm_text_required"]:
        raise AppError("CONFIRMATION_FAILED", f"Type exactly: {info['confirm_text_required']}", 403)
    if info["dependents"]:
        raise AppError("HAS_DEPENDENTS", "Imported rows are referenced by other records: "
                       + ", ".join(f"{k} ({v})" for k, v in info["dependents"].items()), 409)
    backup = create_backup("PRE_IMPORT", user, f"Before reverting import #{import_id}")
    table = info["table"]
    with get_connection(f"IMPORT:revert:{import_id}") as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(f"DELETE FROM {table} WHERE source_import_id = :i", {"i": int(import_id)})
                n = cur.rowcount
                cur.execute("UPDATE dataset_imports SET status = 'REVERTED' WHERE import_id = :i", {"i": int(import_id)})
            conn.commit()
        except oracledb.Error as exc:
            conn.rollback()
            raise map_oracle_error(exc) from exc
    log_audit(user, "DATASET_REVERT", "SUCCESS", target_table=table, target_id=import_id, affected_rows=n,
              details=f"safety backup #{backup['job_id']}")
    return {"import_id": int(import_id), "status": "REVERTED", "rows_deleted": n, "safety_backup_id": backup["job_id"]}


SAMPLE_SCHEMA_OWNERS = ["HR", "CO", "SH", "OE", "PM", "IX", "BI", "CUSTOMER_ORDERS"]


def sample_schema_status():
    """Read-only check of which Oracle sample schemas are visible to the app account."""
    owners = ", ".join(f"'{o}'" for o in SAMPLE_SCHEMA_OWNERS)  # constant list, not user input
    rows = query_all(f"""SELECT owner, COUNT(*) AS tables, SUM(NVL(num_rows, 0)) AS approx_rows
                           FROM all_tables WHERE owner IN ({owners}) GROUP BY owner ORDER BY owner""")
    found = {r["owner"]: r for r in rows}
    return [{"schema": o, "installed_and_visible": o in found,
             "tables": int(found[o]["tables"]) if o in found else 0,
             "approx_rows": int(found[o]["approx_rows"] or 0) if o in found else 0} for o in SAMPLE_SCHEMA_OWNERS]

