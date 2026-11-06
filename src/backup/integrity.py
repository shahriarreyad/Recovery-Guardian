"""SHA-256 integrity verification of backup files.

A matching checksum proves the file is byte-for-byte what was written.
It does NOT prove that a restore will succeed (schema drift, constraint
changes, disk space ...). The restore therefore also re-checks per-table
checksums and verifies the restored data before committing.
"""
import logging

from src.backup import snapshot as snap
from src.backup.service import backup_path
from src.database.errors import AppError
from src.database.pool import execute, query_all, query_one
from src.monitoring.audit import log_audit

log = logging.getLogger(__name__)


def verify_file(path, expected_sha):
    """Pure check, also used by experiments. Returns (status, actual_sha, message)."""
    if not path.exists():
        return "MISSING", None, "Backup file not found in storage."
    try:
        actual = snap.sha256_file(path)
    except OSError as exc:
        return "VERIFY_FAILED", None, f"Could not read file: {exc}"
    if actual != expected_sha:
        return "CORRUPTED", actual, "Checksum mismatch: the file has been modified or damaged."
    return "VERIFIED", actual, "Checksum matches the value recorded at backup time."


def deep_verify(path, job_id):
    """Also parse the file and compare per-table row counts and checksums."""
    try:
        header, tables = snap.read_snapshot(path)
    except Exception as exc:
        return False, f"File cannot be parsed: {type(exc).__name__}"
    expected = {r["table_name"]: r for r in query_all(
        "SELECT table_name, row_count, table_checksum FROM backup_records WHERE job_id = :j", {"j": job_id})}
    for table, records in tables.items():
        exp = expected.get(table)
        if exp is None:
            return False, f"No checksum recorded for {table}"
        if len(records) != exp["row_count"] or snap.checksum_records(records) != exp["table_checksum"]:
            return False, f"Table checksum mismatch for {table}"
    return True, "All table checksums match."


def verify_backup(job_id, user=None, alert=True):
    row = query_one("""SELECT j.status, m.file_name, m.sha256, m.integrity_status FROM backup_jobs j
                         LEFT JOIN backup_metadata m ON m.job_id = j.job_id WHERE j.job_id = :j""",
                    {"j": int(job_id)})
    if not row:
        raise AppError("NOT_FOUND", f"Backup #{job_id} not found.", 404)
    if row["status"] != "SUCCESS" or not row["file_name"]:
        raise AppError("NOT_AVAILABLE", "Only successful backups have files to verify.", 409)
    try:
        path = backup_path(row["file_name"])
        status, actual, message = verify_file(path, row["sha256"])
    except AppError as err:
        status, actual, message = "VERIFY_FAILED", None, err.message

    execute("""UPDATE backup_metadata SET integrity_status = :s, last_verified_at = SYSTIMESTAMP
                WHERE job_id = :j""", {"s": status, "j": int(job_id)}, client_id="APP:verify")
    log_audit(user, "BACKUP_VERIFY", "SUCCESS" if status == "VERIFIED" else "FAILED",
              target_table="BACKUP_JOBS", target_id=job_id, details=f"result={status}")

    if alert and status in ("CORRUPTED", "MISSING") and row["integrity_status"] != status:
        from src.monitoring.alerts import create_alert
        create_alert("BACKUP_CORRUPTED", "CRITICAL", f"Backup #{job_id} is {status.lower()}",
                     message + " This snapshot can no longer be used for recovery.",
                     related_job_id=int(job_id), dedup_minutes=60)
    return {"job_id": int(job_id), "integrity_status": status, "expected_sha256": row["sha256"],
            "actual_sha256": actual, "message": message,
            "note": "A valid checksum confirms file integrity only; it does not by itself guarantee a successful restore."}


def verify_all(user=None):
    rows = query_all("SELECT job_id FROM backup_jobs WHERE status = 'SUCCESS' ORDER BY job_id")
    results = [verify_backup(r["job_id"], user) for r in rows]
    summary = {}
    for r in results:
        summary[r["integrity_status"]] = summary.get(r["integrity_status"], 0) + 1
    return {"checked": len(results), "summary": summary, "results": results}
