"""Recovery preview: what exactly would change if snapshot X were restored.

Nothing is modified here. The preview produces a one-time confirmation
token (only its SHA-256 is stored) that expires after PREVIEW_MINUTES.
"""
import hashlib
import json
import secrets

import oracledb

from src.backup import snapshot as snap
from src.backup.integrity import deep_verify, verify_backup
from src.backup.service import backup_path, get_backup
from src.database import table_registry as reg
from src.database.errors import AppError, map_oracle_error
from src.database.pool import get_connection, query_all, query_one, execute
from src.monitoring.audit import log_audit

PREVIEW_MINUTES = 10
SAMPLE_LIMIT = 20


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def live_state(cursor):
    """{table: {"index": {pk: (hash, rec)}, "count": n, "checksum": sha}} for all tables."""
    state = {}
    for table in reg.TABLE_ORDER:
        h = hashlib.sha256()
        index = {}
        pk = reg.TABLES[table]["pk"]
        for rec in snap.iter_table(cursor, table):
            line = snap.canonical_line(rec)
            h.update(line.encode("utf-8") + b"\n")
            index[rec[pk]] = (hashlib.sha256(line.encode("utf-8")).hexdigest(), rec)
        state[table] = {"index": index, "count": len(index), "checksum": h.hexdigest()}
    return state


def live_checksums(cursor):
    return {t: list(snap.table_checksum_live(cursor, t)) for t in reg.TABLE_ORDER}


def compute_diff(backup_tables, state):
    """Pure diff between snapshot records and live state."""
    changes, samples, imported_removed = [], {}, {}
    for table in reg.TABLE_ORDER:
        pk = reg.TABLES[table]["pk"]
        b_index = {rec[pk]: (snap.row_hash(rec), rec) for rec in backup_tables.get(table, [])}
        l_index = state[table]["index"]
        to_insert = [k for k in b_index if k not in l_index]
        to_delete = [k for k in l_index if k not in b_index]
        to_update = [k for k in b_index if k in l_index and b_index[k][0] != l_index[k][0]]
        changes.append({"table": table, "backup_rows": len(b_index), "live_rows": len(l_index),
                        "to_insert": len(to_insert), "to_delete": len(to_delete), "to_update": len(to_update)})
        samples[table] = {
            "insert": [b_index[k][1] for k in sorted(to_insert)[:SAMPLE_LIMIT]],
            "delete": [l_index[k][1] for k in sorted(to_delete)[:SAMPLE_LIMIT]],
            "update": [{"before": l_index[k][1], "after": b_index[k][1]} for k in sorted(to_update)[:SAMPLE_LIMIT]],
        }
        for k in to_delete:
            imp = l_index[k][1].get("SOURCE_IMPORT_ID")
            if imp:
                imported_removed[imp] = imported_removed.get(imp, 0) + 1
    return changes, samples, imported_removed


def build_preview(backup_id, user):
    b = get_backup(backup_id)
    if b["status"] != "SUCCESS":
        raise AppError("NOT_AVAILABLE", "Only successful backups can be restored.", 409)
    integrity = verify_backup(backup_id, user)
    if integrity["integrity_status"] != "VERIFIED":
        log_audit(user, "RECOVERY_PREVIEW", "DENIED", target_table="BACKUP_JOBS", target_id=backup_id,
                  details=f"integrity={integrity['integrity_status']}")
        raise AppError("BACKUP_NOT_VERIFIED",
                       f"Backup #{backup_id} failed integrity verification ({integrity['integrity_status']}). "
                       "It cannot be used for recovery.", 422, extra={"integrity": integrity["integrity_status"]})
    if int(b["schema_version"] or 0) != reg.SCHEMA_VERSION:
        raise AppError("SCHEMA_VERSION_MISMATCH",
                       f"Backup schema v{b['schema_version']} differs from current schema v{reg.SCHEMA_VERSION}.", 409)

    path = backup_path(b["file_name"])
    ok, msg = deep_verify(path, int(backup_id))
    if not ok:
        raise AppError("BACKUP_NOT_VERIFIED", f"Deep verification failed: {msg}", 422)
    header, backup_tables = snap.read_snapshot(path)

    try:
        with get_connection("APP:preview") as conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                state = live_state(cur)
            conn.commit()
    except oracledb.Error as exc:
        raise map_oracle_error(exc) from exc

    changes, samples, imported_removed = compute_diff(backup_tables, state)
    since = query_all("""SELECT table_name, operation, COUNT(*) AS n FROM data_change_log
                          WHERE changed_at > :t GROUP BY table_name, operation""", {"t": b["started_at"]})
    since_tot = {"I": 0, "U": 0, "D": 0}
    for r in since:
        since_tot[r["operation"]] += int(r["n"])

    warnings = []
    if since_tot["I"]:
        warnings.append(f"{since_tot['I']} row(s) inserted after backup #{backup_id} will be lost.")
    if since_tot["U"]:
        warnings.append(f"{since_tot['U']} update(s) made after backup #{backup_id} will be reverted.")
    for imp, n in sorted(imported_removed.items()):
        warnings.append(f"{n} row(s) that came from dataset import #{imp} will be removed.")
    if not any(c["to_insert"] or c["to_delete"] or c["to_update"] for c in changes):
        warnings.append("The live data already matches this snapshot. Restoring would change nothing.")

    token = secrets.token_urlsafe(24)
    summary = {
        "backup_id": int(backup_id), "backup_started_at": b["started_at"].isoformat(),
        "changes": changes, "changes_since_backup": since_tot,
        "changes_since_backup_by_table": since, "warnings": warnings,
        "imported_rows_removed": {str(k): v for k, v in imported_removed.items()},
        "live_checksums": {t: [state[t]["count"], state[t]["checksum"]] for t in reg.TABLE_ORDER},
        "samples": samples,
    }
    summary_json = json.dumps(summary, default=str)

    execute("""UPDATE recovery_jobs SET status = 'EXPIRED'
                WHERE status = 'PREVIEWED' AND requested_by = :a""", {"a": user["admin_id"]})
    try:
        with get_connection("APP:preview") as conn:
            with conn.cursor() as cur:
                rid = cur.var(int)
                cur.setinputsizes(summary=oracledb.DB_TYPE_CLOB)
                cur.execute("""INSERT INTO recovery_jobs (source_job_id, requested_by, scope, status,
                                       preview_token_hash, preview_expires_at, preview_summary)
                               VALUES (:src, :a, 'FULL', 'PREVIEWED', :th,
                                       SYSTIMESTAMP + NUMTODSINTERVAL(:m, 'MINUTE'), :summary)
                               RETURNING recovery_id INTO :rid""",
                            {"src": int(backup_id), "a": user["admin_id"], "th": token_hash(token),
                             "m": PREVIEW_MINUTES, "summary": summary_json, "rid": rid})
                recovery_id = rid.getvalue()[0]
            conn.commit()
    except oracledb.Error as exc:
        raise map_oracle_error(exc) from exc

    exp = query_one("SELECT preview_expires_at FROM recovery_jobs WHERE recovery_id = :r", {"r": recovery_id})
    log_audit(user, "RECOVERY_PREVIEW", "SUCCESS", target_table="RECOVERY_JOBS", target_id=recovery_id,
              details=f"backup={backup_id}")
    public = {k: v for k, v in summary.items() if k not in ("live_checksums", "samples")}
    return dict(public, recovery_id=recovery_id, confirm_token=token, integrity="VERIFIED",
                expires_at=exp["preview_expires_at"], confirm_text_required=f"RESTORE {int(backup_id)}",
                recovery_type="APPLICATION_SNAPSHOT",
                note="Snapshot recovery restores application tables to a stored snapshot. "
                     "It is not Oracle RMAN point-in-time recovery.")


def load_summary(recovery_id):
    row = query_one("SELECT preview_summary FROM recovery_jobs WHERE recovery_id = :r", {"r": int(recovery_id)})
    if not row or not row["preview_summary"]:
        raise AppError("NOT_FOUND", "Recovery preview not found.", 404)
    summary = row["preview_summary"]
    # Oracle 23ai+ returns CLOB columns with an IS JSON check as Python objects
    return summary if isinstance(summary, dict) else json.loads(summary)


def preview_rows(recovery_id, table, kind):
    table, _ = reg.get_table(table)
    if kind not in ("insert", "delete", "update"):
        raise AppError("VALIDATION_ERROR", "kind must be insert, delete or update.", 422)
    summary = load_summary(recovery_id)
    return {"table": table, "kind": kind, "limit": SAMPLE_LIMIT,
            "rows": summary.get("samples", {}).get(table, {}).get(kind, [])}


def cancel(recovery_id, user):
    n = execute("""UPDATE recovery_jobs SET status = 'CANCELLED', finished_at = SYSTIMESTAMP
                    WHERE recovery_id = :r AND status = 'PREVIEWED' AND requested_by = :a""",
                {"r": int(recovery_id), "a": user["admin_id"]})
    if not n:
        raise AppError("INVALID_STATE", "Only your own pending previews can be cancelled.", 409)
    log_audit(user, "RECOVERY_CANCEL", "SUCCESS", target_table="RECOVERY_JOBS", target_id=recovery_id)
    return {"recovery_id": int(recovery_id), "status": "CANCELLED"}
