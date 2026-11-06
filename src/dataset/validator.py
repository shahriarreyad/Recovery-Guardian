"""Dataset validation.

1. check_file()     - file-level: extension, real content (magic bytes), zip-bomb and macro checks
2. validate_rows()  - row-level: required, types, length, range, enum, FK, duplicates (in file and in Oracle)
Nothing is ever invented: a missing required value is an error, not a default.
"""
import csv
import json
import zipfile

from src.database import table_registry as reg
from src.database.errors import AppError

ALLOWED_EXT = ("csv", "xlsx")
MAX_XLSX_UNCOMPRESSED = 100 * 1024 * 1024
MAX_XLSX_ENTRIES = 2000
ENCODINGS = ("utf-8-sig", "utf-8", "cp1252")


# ---------------------------------------------------------------------------
# File-level checks
# ---------------------------------------------------------------------------
def check_file(path, ext):
    """Returns {"detected_type", "encoding", "delimiter"} or raises AppError."""
    ext = (ext or "").lower()
    if ext not in ALLOWED_EXT:
        raise AppError("INVALID_FILE_TYPE", "Only .csv and .xlsx files are accepted.", 422)
    with open(path, "rb") as f:
        head = f.read(65536)
    if not head:
        raise AppError("EMPTY_DATASET", "The file is empty.", 422)
    return _check_csv(head) if ext == "csv" else _check_xlsx(path, head)


def _check_csv(head):
    if b"\x00" in head:
        raise AppError("INVALID_FILE_CONTENT", "The file is binary, not a text CSV file.", 422)
    if head[:4] == b"PK\x03\x04":
        raise AppError("INVALID_FILE_CONTENT", "This looks like an Excel/ZIP file renamed to .csv.", 422)
    text, encoding = None, None
    for enc in ENCODINGS:
        try:
            # a multibyte char may be cut at the 64 KB boundary
            text = head.decode(enc) if len(head) < 65536 else head[:-4].decode(enc, errors="strict")
            encoding = enc
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise AppError("INVALID_FILE_CONTENT", "The file encoding is not UTF-8 or Windows-1252.", 422)
    sample = "\n".join(text.splitlines()[:50])
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = ","
    return {"detected_type": "CSV", "encoding": encoding, "delimiter": delimiter}


def _check_xlsx(path, head):
    if head[:4] != b"PK\x03\x04":
        raise AppError("INVALID_FILE_CONTENT", "The file is not a real .xlsx workbook.", 422)
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            names = {i.filename for i in infos}
            if len(infos) > MAX_XLSX_ENTRIES:
                raise AppError("INVALID_FILE_CONTENT", "Workbook contains too many parts.", 422)
            if sum(i.file_size for i in infos) > MAX_XLSX_UNCOMPRESSED:
                raise AppError("INVALID_FILE_CONTENT", "Workbook expands to more than 100 MB (possible zip bomb).", 422)
            if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                raise AppError("INVALID_FILE_CONTENT", "The file is not a valid Excel workbook.", 422)
            if any(n.lower().endswith("vbaproject.bin") for n in names):
                raise AppError("INVALID_FILE_CONTENT", "Workbooks with macros are not accepted.", 422)
    except zipfile.BadZipFile:
        raise AppError("INVALID_FILE_CONTENT", "The workbook is damaged.", 422)
    return {"detected_type": "XLSX", "encoding": None, "delimiter": None}


# ---------------------------------------------------------------------------
# Row-level validation
# ---------------------------------------------------------------------------
GENDER_MAP = {"m": "M", "male": "M", "man": "M", "boy": "M", "f": "F", "female": "F", "woman": "F",
              "girl": "F", "o": "O", "other": "O"}


class RowError(Exception):
    def __init__(self, column, code, message, raw=None):
        super().__init__(message)
        self.column, self.code, self.message, self.raw = column, code, message, raw


def _mask(column, raw):
    if raw is None:
        return None
    s = str(raw)
    if column and any(k in column.upper() for k in ("EMAIL", "PHONE", "MOBILE")) and len(s) > 3:
        s = s[:2] + "***"
    return s[:200]


def required_columns(table):
    return [k for k, v in reg.TABLES[table]["columns"].items()
            if v["required"] and not v["readonly"] and v.get("default") is None]


def compatibility(table, mappings):
    """COMPATIBLE / NEEDS_REVIEW / INCOMPATIBLE + missing required columns."""
    mapped = {m["target_column"] for m in mappings if m.get("target_column")}
    missing = [c for c in required_columns(table) if c not in mapped]
    if missing:
        return {"status": "INCOMPATIBLE", "missing_required": missing,
                "message": "Required Oracle columns have no source column: " + ", ".join(missing)
                           + ". The system will not invent values for them."}
    low = [m["source_column"] for m in mappings
           if m.get("target_column") and (m.get("confidence") or 0) < 0.9 and m.get("is_user_modified") != "Y"]
    if low:
        return {"status": "NEEDS_REVIEW", "missing_required": [],
                "message": "Please review low-confidence mappings: " + ", ".join(low[:10])}
    return {"status": "COMPATIBLE", "missing_required": [], "message": "All required columns are mapped."}


def validate_mappings(table, mappings):
    cols = reg.TABLES[table]["columns"]
    seen, errors = set(), {}
    for m in mappings:
        tgt, tr = m.get("target_column"), m.get("transform", "NONE")
        if tr not in ("NONE", "TRIM", "UPPER", "LOWER", "LOOKUP_DEPT", "GENDER_CODE", "TO_JSON_EXTRA"):
            errors[m["source_column"]] = "unknown transform"
            continue
        if not tgt:
            continue
        if tgt not in cols or cols[tgt]["readonly"]:
            errors[m["source_column"]] = f"{tgt} is not an importable column of {table}"
        elif tgt == "EXTRA_ATTRIBUTES":
            if tr != "TO_JSON_EXTRA":
                errors[m["source_column"]] = "EXTRA_ATTRIBUTES requires the TO_JSON_EXTRA transform"
        elif tr == "TO_JSON_EXTRA":
            errors[m["source_column"]] = "TO_JSON_EXTRA can only target EXTRA_ATTRIBUTES"
        elif tgt in seen:
            errors[m["source_column"]] = f"{tgt} is already mapped from another column"
        elif tr == "LOOKUP_DEPT" and tgt != "DEPT_ID":
            errors[m["source_column"]] = "LOOKUP_DEPT can only target DEPT_ID"
        seen.add(tgt)
    if errors:
        raise AppError("VALIDATION_ERROR", "Some mappings are invalid.", 422, fields=errors)


def _apply_transform(tr, raw, dept_lookup, column):
    if raw is None:
        return None
    s = str(raw)
    if tr == "TRIM":
        return s.strip()
    if tr == "UPPER":
        return s.strip().upper()
    if tr == "LOWER":
        return s.strip().lower()
    if tr == "GENDER_CODE":
        key = s.strip().lower()
        if key == "":
            return None
        if key not in GENDER_MAP:
            raise RowError(column, "BAD_ENUM", f"cannot interpret gender value '{s[:20]}' (numeric codes are ambiguous; "
                                               "map manually or ignore the column)", s)
        return GENDER_MAP[key]
    if tr == "LOOKUP_DEPT":
        key = s.strip().upper()
        if key == "":
            return None
        if key.isdigit() and int(key) in dept_lookup["ids"]:
            return int(key)
        if key in dept_lookup["names"]:
            return dept_lookup["names"][key]
        raise RowError(column, "FK_NOT_FOUND", f"department '{s[:40]}' does not exist; import departments first", s)
    return raw


def load_reference_data(conn, table):
    """Parent keys for FK checks and existing natural keys for duplicate checks."""
    from src.database.pool import query_all
    meta = reg.TABLES[table]
    fk_sets = {}
    for col, spec in meta["columns"].items():
        if spec.get("fk"):
            parent = spec["fk"]
            pk = reg.TABLES[parent]["pk"]
            fk_sets[col] = {r["id"] for r in query_all(f"SELECT {pk} AS id FROM {parent}", conn=conn)}
    depts = query_all("SELECT dept_id, UPPER(dept_code) AS code, UPPER(dept_name) AS name FROM departments", conn=conn)
    dept_lookup = {"ids": {d["dept_id"] for d in depts},
                   "names": {**{d["code"]: d["dept_id"] for d in depts}, **{d["name"]: d["dept_id"] for d in depts}}}
    existing = []
    for key_cols in meta["natural_keys"]:
        if key_cols == ["SOURCE_IMPORT_ID", "EXTERNAL_REF"]:
            continue  # always a new import id -> cannot collide with old rows
        rows = query_all(f"SELECT {', '.join(key_cols)} FROM {table}", conn=conn)
        existing.append((key_cols, {tuple(reg.to_json_value(r[c.lower()]) for c in key_cols) for r in rows}))
    return {"fk_sets": fk_sets, "dept_lookup": dept_lookup, "existing_keys": existing}


def validate_rows(df, mappings, table, refs, import_id, date_order="YMD"):
    """Validate every row. Returns (valid_rows, errors, duplicates_in_db).

    valid_rows : list of {COLUMN: value} ready to bind (SOURCE_IMPORT_ID set)
    errors     : list of {row, column, code, message, raw}
    """
    specs = reg.TABLES[table]["columns"]
    active = [m for m in mappings if m.get("target_column")]
    extra_maps = [m for m in active if m["target_column"] == "EXTRA_ATTRIBUTES"]
    col_maps = [m for m in active if m["target_column"] != "EXTRA_ATTRIBUTES"]
    target_cols = [m["target_column"] for m in col_maps]
    key_defs = [k for k in reg.TABLES[table]["natural_keys"] if all(c in target_cols or c == "SOURCE_IMPORT_ID" for c in k)]

    seen_keys = {tuple(k): {} for k in key_defs}
    valid, errors, dup_db = [], [], 0
    records = df.to_dict(orient="records")

    for idx, raw_row in enumerate(records):
        row_no = idx + 2  # header is line 1
        rec, row_errors = {"SOURCE_IMPORT_ID": import_id}, []
        for m in col_maps:
            src, tgt = m["source_column"], m["target_column"]
            raw = raw_row.get(src)
            try:
                val = _apply_transform(m.get("transform", "NONE"), raw, refs["dept_lookup"], src)
                rec[tgt] = reg.coerce_value(specs[tgt], val, date_order)
            except RowError as e:
                row_errors.append(e)
            except reg.CoerceError as e:
                row_errors.append(RowError(src, e.code, f"{tgt}: {e.message}", raw))
        if extra_maps:
            extra = {m["source_column"]: raw_row.get(m["source_column"]) for m in extra_maps
                     if not reg.is_blank(raw_row.get(m["source_column"]))}
            rec["EXTRA_ATTRIBUTES"] = json.dumps(extra, ensure_ascii=False) if extra else None

        # required columns that are mapped but blank are caught by coerce_value;
        # FK existence
        if not row_errors:
            for col, parent_ids in refs["fk_sets"].items():
                v = rec.get(col)
                if v is not None and v not in parent_ids:
                    row_errors.append(RowError(col, "FK_NOT_FOUND",
                                               f"{col} {v} does not exist in {specs[col]['fk']}", v))
        if not row_errors and table == "STUDENTS":
            dob, adm = rec.get("DATE_OF_BIRTH"), rec.get("ADMISSION_DATE")
            if dob and adm and dob >= adm:
                row_errors.append(RowError("DATE_OF_BIRTH", "OUT_OF_RANGE", "date of birth must be before admission date"))

        is_db_dup = False
        if not row_errors:
            for key_cols in key_defs:
                key = tuple(reg.to_json_value(rec.get(c)) for c in key_cols)
                if any(v is None for v in key):
                    continue
                first = seen_keys[tuple(key_cols)].get(key)
                if first:
                    row_errors.append(RowError(",".join(key_cols), "DUP_IN_FILE",
                                               f"duplicate of row {first} ({', '.join(key_cols)})", "|".join(map(str, key))))
                    break
                seen_keys[tuple(key_cols)][key] = row_no
            for key_cols, existing in refs["existing_keys"]:
                if row_errors:
                    break
                if not all(c in rec for c in key_cols):
                    continue
                key = tuple(reg.to_json_value(rec.get(c)) for c in key_cols)
                if key in existing:
                    is_db_dup = True
                    row_errors.append(RowError(",".join(key_cols), "DUP_IN_DB",
                                               f"already exists in Oracle ({', '.join(key_cols)})", "|".join(map(str, key))))
                    break

        if row_errors:
            dup_db += 1 if is_db_dup else 0
            for e in row_errors:
                errors.append({"row": row_no, "column": e.column, "code": e.code, "message": e.message[:500],
                               "raw": _mask(e.column, e.raw)})
        else:
            valid.append(rec)
    return valid, errors, dup_db
