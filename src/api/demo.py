"""Incident simulator for demonstrations and experiments.

Enabled ONLY when DEMO_MODE=true and only for SUPER_ADMIN. Use it on a test
database. Every action performs real DML on Oracle, so the triggers, anomaly
rules and recovery workflow react exactly as they would to a real incident.
"""
from flask import Blueprint

from config import Config
from src.api import body, ok
from src.auth.service import current_user, role_required
from src.backup.service import backup_path, get_backup
from src.database.errors import AppError
from src.database.pool import execute
from src.monitoring.audit import log_audit

bp = Blueprint("demo", __name__, url_prefix="/api/demo")

DELETABLE = {"ENROLLMENTS": "enrollment_id", "PAYMENTS": "payment_id", "STUDENT_PERFORMANCE": "perf_id"}


def _guard():
    if not Config.DEMO_MODE:
        raise AppError("DEMO_DISABLED", "The incident simulator is disabled (DEMO_MODE=false).", 403)


@bp.get("/status")
@role_required("SUPER_ADMIN")
def status():
    return ok({"demo_mode": Config.DEMO_MODE, "deletable_tables": list(DELETABLE)})


@bp.post("/simulate")
@role_required("SUPER_ADMIN")
def simulate():
    _guard()
    data = body()
    action = str(data.get("action") or "")
    user = current_user()
    try:
        count = max(1, min(5000, int(data.get("count") or 300)))
    except (TypeError, ValueError):
        raise AppError("VALIDATION_ERROR", "count must be a number.", 422)

    if action == "mass_delete":
        table = str(data.get("table") or "ENROLLMENTS").upper()
        if table not in DELETABLE:
            raise AppError("VALIDATION_ERROR", f"table must be one of {', '.join(DELETABLE)}", 422)
        pk = DELETABLE[table]
        n = execute(f"""DELETE FROM {table} WHERE {pk} IN (
                          SELECT {pk} FROM (SELECT {pk} FROM {table} ORDER BY DBMS_RANDOM.VALUE)
                           WHERE ROWNUM <= :n)""", {"n": count}, client_id=f"APP:demo:{user['username']}")
        log_audit(user, "DEMO_MASS_DELETE", "SUCCESS", target_table=table, affected_rows=n)
        return ok({"action": action, "table": table, "rows_affected": n,
                   "hint": "The anomaly scanner runs every minute, or press 'Run scan' on the Anomaly page."})

    if action == "mass_update":
        n = execute("""UPDATE payments SET status = 'REFUNDED' WHERE payment_id IN (
                         SELECT payment_id FROM (SELECT payment_id FROM payments WHERE status <> 'REFUNDED'
                                                 ORDER BY DBMS_RANDOM.VALUE) WHERE ROWNUM <= :n)""",
                    {"n": count}, client_id=f"APP:demo:{user['username']}")
        log_audit(user, "DEMO_MASS_UPDATE", "SUCCESS", target_table="PAYMENTS", affected_rows=n)
        return ok({"action": action, "table": "PAYMENTS", "rows_affected": n})

    if action == "corrupt_backup":
        try:
            job_id = int(data.get("backup_id"))
        except (TypeError, ValueError):
            raise AppError("VALIDATION_ERROR", "backup_id is required.", 422)
        b = get_backup(job_id)
        if b["status"] != "SUCCESS":
            raise AppError("NOT_AVAILABLE", "Only successful backups have files.", 409)
        path = backup_path(b["file_name"])
        if not path.exists():
            raise AppError("MISSING", "Backup file is already missing.", 410)
        with open(path, "r+b") as f:
            f.seek(0, 2)
            size = f.tell()
            pos = size // 2
            f.seek(pos)
            byte = f.read(1)
            f.seek(pos)
            f.write(bytes([(byte[0] ^ 0xFF) if byte else 0]))
        log_audit(user, "DEMO_CORRUPT_BACKUP", "SUCCESS", target_table="BACKUP_JOBS", target_id=job_id)
        return ok({"action": action, "backup_id": job_id, "flipped_byte_at": pos,
                   "hint": "Press Verify on the Backups page to detect the corruption."})

    raise AppError("VALIDATION_ERROR", "action must be mass_delete, mass_update or corrupt_backup.", 422)
