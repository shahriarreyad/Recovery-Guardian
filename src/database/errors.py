"""Application errors and Oracle error translation.

Clients only ever see a stable error code and a safe message. Raw ORA
messages are logged on the server, never returned.
"""
import logging
import re

log = logging.getLogger(__name__)


class AppError(Exception):
    def __init__(self, code, message, status=400, fields=None, extra=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.fields = fields or {}
        self.extra = extra or {}

    def to_dict(self):
        err = {"code": self.code, "message": self.message}
        if self.fields:
            err["fields"] = self.fields
        err.update(self.extra)
        return {"success": False, "error": err}


# Friendly messages for named constraints (see data/schema.sql)
CONSTRAINT_MESSAGES = {
    "UQ_DEPT_CODE": "A department with this code already exists.",
    "UQ_DEPT_NAME": "A department with this name already exists.",
    "UQ_TEACHERS_EMAIL": "A teacher with this email already exists.",
    "UQ_STUDENTS_CODE": "A student with this student code already exists.",
    "UQ_STUDENTS_EMAIL": "A student with this email already exists.",
    "UQ_COURSES_CODE": "A course with this code already exists.",
    "UQ_ENROLL": "This student is already enrolled in this course for this semester.",
    "UQ_PAYMENTS_REF": "A payment with this reference number already exists.",
    "UQ_PERF_EXT": "This external reference already exists in this import.",
    "UQ_ADMIN_USERNAME": "This username is already taken.",
    "UQ_ADMIN_EMAIL": "This email is already used by another admin.",
    "UX_BJ_ONE_RUNNING": "Another backup is already running.",
    "UX_RJ_ONE_RUNNING": "Another recovery is already running.",
    "UX_DI_ONE_IMPORTING": "Another dataset import is already running.",
    "UX_DF_SHA_ACTIVE": "This exact file has already been uploaded.",
    "CK_STUDENTS_DOB": "Date of birth must be before the admission date.",
}

CONNECTION_CODES = {
    "ORA-01017", "ORA-12154", "ORA-12514", "ORA-12541", "ORA-12543", "ORA-12170",
    "ORA-03113", "ORA-03114", "ORA-03135", "ORA-01033", "ORA-01034", "ORA-12505",
}


def _constraint_name(message):
    m = re.search(r"\(([A-Z0-9_$#]+)\.([A-Z0-9_$#]+)\)", message or "")
    return m.group(2) if m else None


def oracle_error_info(exc):
    """Return (full_code, message) for an oracledb exception."""
    try:
        err = exc.args[0]
        code = getattr(err, "full_code", None) or ""
        msg = getattr(err, "message", None) or str(err)
        return code, msg
    except Exception:  # pragma: no cover - defensive
        return "", str(exc)


def map_oracle_error(exc):
    """Translate an oracledb.Error into an AppError."""
    code, msg = oracle_error_info(exc)
    log.warning("Oracle error %s: %s", code, msg)
    cname = _constraint_name(msg)
    friendly = CONSTRAINT_MESSAGES.get(cname or "")

    if code in CONNECTION_CODES or code.startswith("DPY-6") or code.startswith("DPY-4011") or code.startswith("DPY-1"):
        return AppError("DB_UNAVAILABLE", "The database is not reachable right now.", 503)
    if code == "ORA-00001":
        return AppError("DUPLICATE", friendly or "A record with the same unique value already exists.", 409,
                        extra={"constraint": cname})
    if code == "ORA-02291":
        return AppError("INVALID_REFERENCE", "A referenced parent record does not exist.", 422,
                        extra={"constraint": cname})
    if code == "ORA-02292":
        return AppError("HAS_DEPENDENTS", "This record has dependent records and cannot be deleted.", 409,
                        extra={"constraint": cname})
    if code == "ORA-02290":
        return AppError("CHECK_VIOLATION", friendly or "A value violates a database rule.", 422,
                        extra={"constraint": cname})
    if code in ("ORA-01400", "ORA-01407"):
        return AppError("REQUIRED_MISSING", "A required value is missing.", 422)
    if code in ("ORA-12899", "ORA-01438"):
        return AppError("VALUE_TOO_LARGE", "A value is too large for its column.", 422)
    if code == "ORA-00054":
        return AppError("RESOURCE_BUSY", "Tables are locked by another session. Try again shortly.", 409)
    if code == "ORA-20001":
        return AppError("IMMUTABLE", "Backup checksums cannot be modified.", 403)
    return AppError("DATABASE_ERROR", "The database rejected the operation.", 500, extra={"ora_code": code})
