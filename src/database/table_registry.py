"""Whitelist + metadata for every university table.

This is the single source of truth used by:
  * CRUD (Database Explorer)      -> allowed tables/columns, form fields
  * Backup / restore              -> table order, column order, column types
  * Dataset import validation     -> types, lengths, ranges, enums, FKs, natural keys

Table and column names in dynamic SQL are ONLY ever taken from this module,
never from user input. Values are always bound.
"""
import json
import re
from datetime import date, datetime

SCHEMA_VERSION = 1

# Parent -> child. Backups/inserts use this order, deletes use the reverse.
TABLE_ORDER = [
    "DEPARTMENTS", "TEACHERS", "STUDENTS", "COURSES",
    "ENROLLMENTS", "PAYMENTS", "STUDENT_PERFORMANCE",
]

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def c(type_, required=False, readonly=False, max_len=None, min=None, max=None,
      choices=None, fk=None, case=None, default=None, label=None, auto=False, pattern=None):
    return {
        "type": type_, "required": required, "readonly": readonly, "max_len": max_len,
        "min": min, "max": max, "choices": choices, "fk": fk, "case": case,
        "default": default, "label": label, "auto": auto, "pattern": pattern,
    }


SYS_COLS = {
    "SOURCE_IMPORT_ID": c("int", readonly=True, label="Import #"),
    "CREATED_AT": c("timestamp", readonly=True, label="Created"),
    "UPDATED_AT": c("timestamp", readonly=True, label="Updated"),
}


def _with_sys(cols, include_import=True):
    out = dict(cols)
    for k, v in SYS_COLS.items():
        if k == "SOURCE_IMPORT_ID" and not include_import:
            continue
        out[k] = v
    return out


TABLES = {
    "DEPARTMENTS": {
        "label": "Departments", "pk": "DEPT_ID", "display": "DEPT_NAME",
        "search": ["DEPT_CODE", "DEPT_NAME"],
        "natural_keys": [["DEPT_CODE"], ["DEPT_NAME"]],
        "columns": _with_sys({
            "DEPT_ID": c("int", readonly=True, auto=True, label="ID"),
            "DEPT_CODE": c("str", required=True, max_len=10, case="upper", label="Code"),
            "DEPT_NAME": c("str", required=True, max_len=100, label="Name"),
            "ESTABLISHED_YEAR": c("int", min=1900, max=2100, label="Established"),
        }),
    },
    "TEACHERS": {
        "label": "Teachers", "pk": "TEACHER_ID", "display": "FULL_NAME",
        "search": ["FULL_NAME", "EMAIL", "DESIGNATION"],
        "natural_keys": [["EMAIL"]],
        "columns": _with_sys({
            "TEACHER_ID": c("int", readonly=True, auto=True, label="ID"),
            "DEPT_ID": c("int", required=True, fk="DEPARTMENTS", label="Department"),
            "FULL_NAME": c("str", required=True, max_len=100, label="Name"),
            "EMAIL": c("str", required=True, max_len=120, case="lower", pattern="email", label="Email"),
            "DESIGNATION": c("enum", required=True, choices=[
                "Lecturer", "Senior Lecturer", "Assistant Professor", "Associate Professor", "Professor"]),
            "HIRE_DATE": c("date", required=True, label="Hire date"),
            "SALARY": c("float", min=0.01, max=99999999.99),
            "STATUS": c("enum", required=True, choices=["ACTIVE", "ON_LEAVE", "RETIRED"], default="ACTIVE"),
        }),
    },
    "STUDENTS": {
        "label": "Students", "pk": "STUDENT_ID", "display": "FULL_NAME",
        "search": ["STUDENT_CODE", "FULL_NAME", "EMAIL"],
        "natural_keys": [["STUDENT_CODE"], ["EMAIL"]],
        "columns": _with_sys({
            "STUDENT_ID": c("int", readonly=True, auto=True, label="ID"),
            "STUDENT_CODE": c("str", required=True, max_len=20, case="upper", label="Student code"),
            "DEPT_ID": c("int", required=True, fk="DEPARTMENTS", label="Department"),
            "FULL_NAME": c("str", required=True, max_len=100, label="Name"),
            "EMAIL": c("str", required=True, max_len=120, case="lower", pattern="email"),
            "PHONE": c("str", max_len=20),
            "GENDER": c("enum", choices=["M", "F", "O"]),
            "DATE_OF_BIRTH": c("date", label="Date of birth"),
            "ADMISSION_DATE": c("date", required=True, label="Admission date"),
            "CGPA": c("float", min=0, max=4),
            "STATUS": c("enum", required=True, choices=["ACTIVE", "GRADUATED", "SUSPENDED", "DROPPED"], default="ACTIVE"),
        }),
    },
    "COURSES": {
        "label": "Courses", "pk": "COURSE_ID", "display": "COURSE_CODE",
        "search": ["COURSE_CODE", "TITLE"],
        "natural_keys": [["COURSE_CODE"]],
        "columns": _with_sys({
            "COURSE_ID": c("int", readonly=True, auto=True, label="ID"),
            "COURSE_CODE": c("str", required=True, max_len=12, case="upper", label="Code"),
            "TITLE": c("str", required=True, max_len=150),
            "CREDITS": c("float", required=True, min=0.5, max=4.5),
            "DEPT_ID": c("int", required=True, fk="DEPARTMENTS", label="Department"),
            "TEACHER_ID": c("int", fk="TEACHERS", label="Teacher"),
        }),
    },
    "ENROLLMENTS": {
        "label": "Enrollments", "pk": "ENROLLMENT_ID", "display": "ENROLLMENT_ID",
        "search": ["SEMESTER", "GRADE"],
        "natural_keys": [["STUDENT_ID", "COURSE_ID", "SEMESTER"]],
        "columns": _with_sys({
            "ENROLLMENT_ID": c("int", readonly=True, auto=True, label="ID"),
            "STUDENT_ID": c("int", required=True, fk="STUDENTS", label="Student"),
            "COURSE_ID": c("int", required=True, fk="COURSES", label="Course"),
            "SEMESTER": c("str", required=True, max_len=12),
            "ENROLLED_ON": c("date", required=True, label="Enrolled on"),
            "GRADE": c("enum", choices=["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "D", "F", "W", "I"]),
            "GRADE_POINT": c("float", min=0, max=4, label="Grade point"),
        }),
    },
    "PAYMENTS": {
        "label": "Payments", "pk": "PAYMENT_ID", "display": "REFERENCE_NO",
        "search": ["REFERENCE_NO", "PAYMENT_TYPE", "METHOD", "STATUS"],
        "natural_keys": [["REFERENCE_NO"]],
        "columns": _with_sys({
            "PAYMENT_ID": c("int", readonly=True, auto=True, label="ID"),
            "STUDENT_ID": c("int", required=True, fk="STUDENTS", label="Student"),
            "AMOUNT": c("float", required=True, min=0.01, max=99999999.99),
            "PAYMENT_DATE": c("date", required=True, label="Payment date"),
            "PAYMENT_TYPE": c("enum", required=True, choices=["TUITION", "ADMISSION", "EXAM", "LIBRARY", "OTHER"], label="Type"),
            "METHOD": c("enum", required=True, choices=["CASH", "BANK", "BKASH", "NAGAD", "CARD"]),
            "STATUS": c("enum", required=True, choices=["PAID", "PENDING", "FAILED", "REFUNDED"], default="PAID"),
            "REFERENCE_NO": c("str", required=True, max_len=30, case="upper", label="Reference"),
        }),
    },
    "STUDENT_PERFORMANCE": {
        "label": "Student Performance (imported)", "pk": "PERF_ID", "display": "EXTERNAL_REF",
        "search": ["EXTERNAL_REF", "GENDER", "GRADE_CLASS"],
        "natural_keys": [["SOURCE_IMPORT_ID", "EXTERNAL_REF"]],
        "allow_create": False,   # rows only come from dataset imports
        "columns": {
            "PERF_ID": c("int", readonly=True, auto=True, label="ID"),
            "SOURCE_IMPORT_ID": c("int", readonly=True, label="Import #"),
            "EXTERNAL_REF": c("str", max_len=50, label="External ref"),
            "STUDENT_ID": c("int", fk="STUDENTS", label="Linked student"),
            "AGE": c("int", min=5, max=100),
            "GENDER": c("str", max_len=10),
            "STUDY_HOURS_WEEKLY": c("float", min=0, max=168, label="Study h/week"),
            "ABSENCES": c("int", min=0, max=9999),
            "ATTENDANCE_PCT": c("float", min=0, max=100, label="Attendance %"),
            "GPA": c("float", min=0, max=5),
            "GRADE_CLASS": c("str", max_len=10, label="Grade class"),
            "EXTRA_ATTRIBUTES": c("json", label="Extra attributes"),
            "CREATED_AT": c("timestamp", readonly=True, label="Created"),
            "UPDATED_AT": c("timestamp", readonly=True, label="Updated"),
        },
    },
}

# FK children of each table (for revert/delete explanations)
CHILDREN = {
    "DEPARTMENTS": ["TEACHERS", "STUDENTS", "COURSES"],
    "TEACHERS": ["COURSES"],
    "STUDENTS": ["ENROLLMENTS", "PAYMENTS", "STUDENT_PERFORMANCE"],
    "COURSES": ["ENROLLMENTS"],
    "ENROLLMENTS": [], "PAYMENTS": [], "STUDENT_PERFORMANCE": [],
}


def get_table(name):
    key = (name or "").upper()
    if key not in TABLES:
        from src.database.errors import AppError
        raise AppError("UNKNOWN_TABLE", f"Table '{name}' is not available.", 404)
    return key, TABLES[key]


def column_names(table):
    return list(TABLES[table]["columns"].keys())


def editable_columns(table):
    return [k for k, v in TABLES[table]["columns"].items() if not v["readonly"]]


def search_columns(table):
    """Text, enum and date columns matched by the Explorer search (LIKE).

    The curated "search" list comes first; every other text/enum/date column
    is added so e.g. phone numbers, status and dates are searchable too.
    """
    cols = TABLES[table]["columns"]
    out = [c for c in TABLES[table].get("search", []) if c in cols]
    out += [k for k, v in cols.items() if v["type"] in ("str", "enum", "date") and k not in out]
    return out


def id_columns(table):
    """Numeric identifier columns matched exactly when the query is a whole number:
    the primary key, every foreign key and the import id."""
    t = TABLES[table]
    cols = t["columns"]
    out = [t["pk"]]
    out += [k for k, v in cols.items() if v.get("fk") and k not in out]
    if "SOURCE_IMPORT_ID" in cols:
        out.append("SOURCE_IMPORT_ID")
    return out


def public_metadata():
    """Metadata safe to send to the browser (used to build forms)."""
    out = []
    for name in TABLE_ORDER:
        t = TABLES[name]
        out.append({
            "name": name, "label": t["label"], "pk": t["pk"], "display": t["display"],
            "allow_create": t.get("allow_create", True),
            "search_columns": search_columns(name),
            "id_columns": id_columns(name),
            "columns": [{"name": k, **{kk: vv for kk, vv in v.items()}} for k, v in t["columns"].items()],
        })
    return out


# ---------------------------------------------------------------------------
# Value coercion / validation (shared by CRUD and dataset import)
# ---------------------------------------------------------------------------
class CoerceError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


DATE_PATTERNS = {
    "YMD": ["%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"],
    "DMY": ["%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y"],
    "MDY": ["%m/%d/%Y", "%m-%d-%Y", "%m.%d.%Y", "%m/%d/%y"],
}


def parse_date(raw, order="YMD"):
    if isinstance(raw, datetime):
        return raw
    if isinstance(raw, date):
        return datetime(raw.year, raw.month, raw.day)
    s = str(raw).strip()
    # ISO first (also accepts "2024-01-05T10:00:00" / "2024-01-05 00:00:00")
    try:
        return datetime.fromisoformat(s.replace("Z", ""))
    except ValueError:
        pass
    for fmt in DATE_PATTERNS.get(order, []) + DATE_PATTERNS["YMD"]:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise CoerceError("TYPE_MISMATCH", f"'{s[:40]}' is not a valid date ({order} order expected)")


def is_blank(raw):
    return raw is None or (isinstance(raw, str) and raw.strip() == "") or \
        (isinstance(raw, float) and raw != raw)


def coerce_value(spec, raw, date_order="YMD"):
    """Convert raw input to the Python value to bind. Raises CoerceError."""
    if is_blank(raw):
        if spec["required"] and spec.get("default") is None:
            raise CoerceError("REQUIRED_MISSING", "value is required")
        return spec.get("default")

    t = spec["type"]
    if t == "int":
        try:
            f = float(str(raw).strip())
        except ValueError:
            raise CoerceError("TYPE_MISMATCH", f"'{str(raw)[:40]}' is not a whole number")
        if f != int(f):
            raise CoerceError("TYPE_MISMATCH", f"'{raw}' is not a whole number")
        val = int(f)
    elif t == "float":
        try:
            val = float(str(raw).strip())
        except ValueError:
            raise CoerceError("TYPE_MISMATCH", f"'{str(raw)[:40]}' is not a number")
        if val != val or val in (float("inf"), float("-inf")):
            raise CoerceError("TYPE_MISMATCH", "number is not finite")
    elif t in ("date", "timestamp"):
        val = parse_date(raw, date_order)
        if t == "date":
            val = datetime(val.year, val.month, val.day)
        if not (1900 <= val.year <= 2100):
            raise CoerceError("OUT_OF_RANGE", f"year {val.year} is outside 1900-2100")
    elif t == "enum":
        s = str(raw).strip()
        match = next((ch for ch in spec["choices"] if ch.upper() == s.upper()), None)
        if match is None:
            raise CoerceError("BAD_ENUM", f"'{s[:40]}' is not one of: {', '.join(spec['choices'])}")
        val = match
    elif t == "json":
        if isinstance(raw, (dict, list)):
            val = json.dumps(raw, ensure_ascii=False)
        else:
            try:
                json.loads(str(raw))
            except ValueError:
                raise CoerceError("TYPE_MISMATCH", "value is not valid JSON")
            val = str(raw)
    else:  # str
        val = str(raw).strip()
        if spec.get("case") == "upper":
            val = val.upper()
        elif spec.get("case") == "lower":
            val = val.lower()
        if spec.get("max_len") and len(val) > spec["max_len"]:
            raise CoerceError("TOO_LONG", f"length {len(val)} exceeds {spec['max_len']} characters")
        if spec.get("pattern") == "email" and not EMAIL_RE.match(val):
            raise CoerceError("TYPE_MISMATCH", f"'{val[:40]}' is not a valid email")

    if t in ("int", "float"):
        if spec.get("min") is not None and val < spec["min"]:
            raise CoerceError("OUT_OF_RANGE", f"{val} is below the minimum {spec['min']}")
        if spec.get("max") is not None and val > spec["max"]:
            raise CoerceError("OUT_OF_RANGE", f"{val} is above the maximum {spec['max']}")
    return val


def validate_record(table, data, partial=False, date_order="YMD"):
    """Validate a dict of {COLUMN: raw}. Returns (clean_dict, field_errors)."""
    cols = TABLES[table]["columns"]
    clean, errors = {}, {}
    upper = {str(k).upper(): v for k, v in (data or {}).items()}
    for name, spec in cols.items():
        if spec["readonly"]:
            continue
        if partial and name not in upper:
            continue
        try:
            clean[name] = coerce_value(spec, upper.get(name), date_order)
        except CoerceError as e:
            errors[name] = e.message
    # cross-field rule mirrored from ck_students_dob
    if table == "STUDENTS" and not errors:
        dob, adm = clean.get("DATE_OF_BIRTH"), clean.get("ADMISSION_DATE")
        if dob and adm and dob >= adm:
            errors["DATE_OF_BIRTH"] = "must be before the admission date"
    return clean, errors


def to_json_value(value):
    """Canonical JSON-safe representation used in backups and API responses."""
    if isinstance(value, datetime):
        return value.isoformat(timespec="microseconds")
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day).isoformat(timespec="microseconds")
    if isinstance(value, (dict, list)):
        # Oracle 23ai+ fetches IS JSON CLOBs as Python objects; keep a canonical JSON string
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return value


def from_json_value(spec_type, value):
    """Reverse of to_json_value for restore."""
    if value is None:
        return None
    if spec_type in ("date", "timestamp"):
        return datetime.fromisoformat(value)
    return value
