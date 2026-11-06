"""Transaction-safe snapshot restore.

Order of operations
  1. confirmation token + typed text + password re-check   (execute_restore)
  2. integrity re-verification + deep per-table checksum
  3. automatic PRE_RESTORE safety backup
  4. ONE transaction (CLIENT_IDENTIFIER = ARG_RESTORE:<id>, triggers skip logging):
       LOCK TABLE ... IN EXCLUSIVE MODE NOWAIT
       live data still equals the preview?            else ROLLBACK
       DELETE child -> parent, INSERT parent -> child  (executemany batches)
       per-table checksums equal the backup?          else ROLLBACK
     COMMIT
  5. referential-integrity (orphan) check, logs, audit, email
Step logs use separate connections so they survive a rollback.
"""
import hmac
import logging
import time

import oracledb

from src.auth.service import verify_password
from src.backup import snapshot as snap
from src.backup.integrity import deep_verify, verify_backup
from src.backup.service import backup_path, create_backup, get_backup
from src.database import table_registry as reg
from src.database.binds import input_sizes
from src.database.errors import AppError, map_oracle_error
from src.database.pool import execute, get_connection, query_all, query_one
from src.monitoring.audit import log_audit, sanitize
from src.recovery.preview import live_checksums, load_summary, token_hash

log = logging.getLogger(__name__)
INSERT_BATCH = 1000

ORPHAN_CHECKS = {
    "teachers_without_dept": "SELECT COUNT(*) AS n FROM teachers t LEFT JOIN departments d ON d.dept_id = t.dept_id WHERE d.dept_id IS NULL",
    "students_without_dept": "SELECT COUNT(*) AS n FROM students s LEFT JOIN departments d ON d.dept_id = s.dept_id WHERE d.dept_id IS NULL",
    "courses_without_dept": "SELECT COUNT(*) AS n FROM courses c LEFT JOIN departments d ON d.dept_id = c.dept_id WHERE d.dept_id IS NULL",
    "courses_missing_teacher": "SELECT COUNT(*) AS n FROM courses c LEFT JOIN teachers t ON t.teacher_id = c.teacher_id WHERE c.teacher_id IS NOT NULL AND t.teacher_id IS NULL",
    "enrollments_without_student": "SELECT COUNT(*) AS n FROM enrollments e LEFT JOIN students s ON s.student_id = e.student_id WHERE s.student_id IS NULL",
    "enrollments_without_course": "SELECT COUNT(*) AS n FROM enrollments e LEFT JOIN courses c ON c.course_id = e.course_id WHERE c.course_id IS NULL",
    "payments_without_student": "SELECT COUNT(*) AS n FROM payments p LEFT JOIN students s ON s.student_id = p.student_id WHERE s.student_id IS NULL",
    "performance_missing_student": "SELECT COUNT(*) AS n FROM student_performance sp LEFT JOIN students s ON s.student_id = sp.student_id WHERE sp.student_id IS NOT NULL AND s.student_id IS NULL",
}


def orphan_report():
    out = {name: int(query_one(sql)["n"]) for name, sql in ORPHAN_CHECKS.items()}
    return {"checks": out, "total_orphans": sum(out.values())}


class _StepLog:
    def __init__(self, recovery_id):
        self.rid = recovery_id
        self.n = 0

    def __call__(self, name, status="OK", table=None, rows=None, message=None):
        self.n += 1
        try:
            execute("""INSERT INTO recovery_logs (recovery_id, step_no, step_name, table_name, status,
                                                  rows_affected, message)
                       VALUES (:r, :n, :s, :t, :st, :nrows, :m)""",
                    {"r": self.rid, "n": self.n, "s": name[:50], "t": table, "st": status, "nrows": rows,
                     "m": sanitize(message, 1000)}, client_id="APP:recovery-log")
        except AppError:
            log.error("Could not write recovery log step %s", name)


def execute_restore(recovery_id, confirm_token, confirm_text, password, user):
    job = query_one("""SELECT recovery_id, source_job_id, requested_by, status, preview_token_hash,
                              CASE WHEN preview_expires_at > SYSTIMESTAMP THEN 0 ELSE 1 END AS expired
                         FROM recovery_jobs WHERE recovery_id = :r""", {"r": int(recovery_id)})
    if not job:
        raise AppError("NOT_FOUND", "Recovery preview not found.", 404)

    def deny(code, message, status=403):
        log_audit(user, "RECOVERY_EXECUTE", "DENIED", target_table="RECOVERY_JOBS", target_id=recovery_id,
                  details=code)
        raise AppError(code, message, status)

    if job["requested_by"] != user["admin_id"]:
        deny("FORBIDDEN", "Only the admin who created the preview can execute it.")
    if job["status"] != "PREVIEWED":
        deny("INVALID_STATE", f"This recovery is {job['status']} and cannot be executed.", 409)
    if job["expired"]:
        execute("UPDATE recovery_jobs SET status = 'EXPIRED' WHERE recovery_id = :r", {"r": int(recovery_id)})
        deny("PREVIEW_EXPIRED", "The preview has expired. Generate a new preview.", 410)
    if not confirm_token or not hmac.compare_digest(token_hash(confirm_token), job["preview_token_hash"] or ""):
        deny("CONFIRMATION_FAILED", "Invalid confirmation token.")
    expected = f"RESTORE {job['source_job_id']}"
    if (confirm_text or "").strip() != expected:
        deny("CONFIRMATION_FAILED", f"Type exactly: {expected}")
    if not verify_password(user["admin_id"], password):
        deny("CONFIRMATION_FAILED", "Password is incorrect.")

    try:
        n = execute("""UPDATE recovery_jobs SET status = 'RUNNING', started_at = SYSTIMESTAMP
                        WHERE recovery_id = :r AND status = 'PREVIEWED'""", {"r": int(recovery_id)})
    except AppError as err:
        if err.code == "DUPLICATE":
            raise AppError("RECOVERY_IN_PROGRESS", "Another recovery is already running.", 409)
        raise
    if not n:
        raise AppError("INVALID_STATE", "This recovery was already started.", 409)
    return perform_restore(int(recovery_id), int(job["source_job_id"]), user)


def perform_restore(recovery_id, backup_id, user, safety_backup=True):
    """Run the restore for a recovery job already marked RUNNING."""
    step = _StepLog(recovery_id)
    started = time.perf_counter()
    in_txn = False
    deleted = inserted = 0
    try:
        step("START", message=f"Restoring application snapshot #{backup_id}")
        integ = verify_backup(backup_id, user)
        if integ["integrity_status"] != "VERIFIED":
            raise AppError("BACKUP_NOT_VERIFIED", f"Integrity check returned {integ['integrity_status']}.", 422)
        b = get_backup(backup_id)
        path = backup_path(b["file_name"])
        ok, msg = deep_verify(path, backup_id)
        if not ok:
            raise AppError("BACKUP_NOT_VERIFIED", msg, 422)
        step("VERIFY_CHECKSUM", message="File SHA-256 and per-table checksums match.")

        header, tables = snap.read_snapshot(path)
        expected = {r["table_name"]: r for r in b["tables"]}
        preview = load_summary(recovery_id)

        safety_id = None
        if safety_backup:
            sb = create_backup("PRE_RESTORE", user, f"Safety backup before recovery #{recovery_id}")
            safety_id = sb["job_id"]
            execute("UPDATE recovery_jobs SET safety_backup_job_id = :s WHERE recovery_id = :r",
                    {"s": safety_id, "r": recovery_id})
            step("SAFETY_BACKUP", rows=sb["total_records"], message=f"Safety backup #{safety_id} created.")

        with get_connection(f"ARG_RESTORE:{recovery_id}") as conn:
            with conn.cursor() as cur:
                in_txn = True
                cur.execute(f"LOCK TABLE {', '.join(reg.TABLE_ORDER)} IN EXCLUSIVE MODE NOWAIT")
                step("LOCK_TABLES", message="Exclusive locks acquired on all application tables.")

                current = live_checksums(cur)
                if current != preview["live_checksums"]:
                    raise AppError("DATA_CHANGED_SINCE_PREVIEW",
                                   "Data changed after the preview was generated. Generate a new preview.", 409)
                step("CHECK_UNCHANGED", message="Live data is unchanged since the preview.")

                for table in reversed(reg.TABLE_ORDER):
                    cur.execute(f"DELETE FROM {table}")
                    deleted += cur.rowcount
                    step("DELETE", table=table, rows=cur.rowcount)

                for table in reg.TABLE_ORDER:
                    cols = reg.column_names(table)
                    specs = reg.TABLES[table]["columns"]
                    rows = [tuple(reg.from_json_value(specs[c]["type"], rec.get(c)) for c in cols)
                            for rec in tables[table]]
                    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(':%d' % (i + 1) for i in range(len(cols)))})"
                    for i in range(0, len(rows), INSERT_BATCH):
                        cur.setinputsizes(*input_sizes(table, cols))
                        cur.executemany(sql, rows[i:i + INSERT_BATCH])
                    inserted += len(rows)
                    step("INSERT", table=table, rows=len(rows))

                after = live_checksums(cur)
                mismatched = [t for t in reg.TABLE_ORDER
                              if after[t][0] != expected[t]["row_count"] or after[t][1] != expected[t]["table_checksum"]]
                if mismatched:
                    raise AppError("VERIFICATION_FAILED",
                                   f"Restored data does not match the snapshot for: {', '.join(mismatched)}", 500)
                step("VERIFY_RESTORED", message="All restored tables match the snapshot checksums.")
            conn.commit()
            in_txn = False
            step("COMMIT", message="Transaction committed.")

        orphans = orphan_report()
        verification = "PASSED" if orphans["total_orphans"] == 0 else "FAILED"
        step("FK_INTEGRITY", status="OK" if verification == "PASSED" else "FAILED",
             rows=orphans["total_orphans"], message=f"Orphan rows: {orphans['total_orphans']}")
        duration = int((time.perf_counter() - started) * 1000)
        execute("""UPDATE recovery_jobs SET status = 'SUCCESS', finished_at = SYSTIMESTAMP, duration_ms = :d,
                          rows_inserted = :i, rows_deleted = :x, verification_status = :v
                    WHERE recovery_id = :r""",
                {"d": duration, "i": inserted, "x": deleted, "v": verification, "r": recovery_id})
        log_audit(user, "RECOVERY_EXECUTE", "SUCCESS", target_table="RECOVERY_JOBS", target_id=recovery_id,
                  affected_rows=inserted, duration_ms=duration, details=f"backup={backup_id} safety={safety_id}")
        from src.notifications.mailer import notify_event
        notify_event("RECOVERY_DONE", f"Recovery #{recovery_id} completed",
                     f"Snapshot #{backup_id} was restored by {user.get('username')}.\n"
                     f"Rows deleted: {deleted}, rows inserted: {inserted}, duration: {duration} ms.\n"
                     f"Checksum verification: PASSED. Referential integrity: {verification}.\n"
                     f"Safety backup created before restore: #{safety_id}.")
        return {"recovery_id": recovery_id, "status": "SUCCESS", "backup_id": backup_id,
                "safety_backup_id": safety_id, "rows_deleted": deleted, "rows_inserted": inserted,
                "duration_ms": duration,
                "verification": {"status": verification, "checksums_match": True,
                                 "orphans": orphans["total_orphans"], "checks": orphans["checks"]}}

    except Exception as exc:
        duration = int((time.perf_counter() - started) * 1000)
        if isinstance(exc, oracledb.Error):
            err = map_oracle_error(exc)
        elif isinstance(exc, AppError):
            err = exc
        else:
            log.exception("Restore crashed")
            err = AppError("RESTORE_FAILED", f"{type(exc).__name__}: {exc}", 500)
        final = "ROLLED_BACK" if in_txn else "FAILED"
        step("ERROR", status="FAILED", message=f"{err.code}: {err.message}")
        if in_txn:
            step("ROLLBACK", message="Transaction rolled back. Live data is unchanged.")
        execute("""UPDATE recovery_jobs SET status = :s, finished_at = SYSTIMESTAMP, duration_ms = :d,
                          error_message = :e WHERE recovery_id = :r""",
                {"s": final, "d": duration, "e": sanitize(f"{err.code}: {err.message}", 1000), "r": recovery_id})
        log_audit(user, "RECOVERY_EXECUTE", "FAILED", target_table="RECOVERY_JOBS", target_id=recovery_id,
                  duration_ms=duration, details=err.code)
        raise AppError(err.code if err.code != "DATABASE_ERROR" else "RESTORE_FAILED",
                       err.message + (" The transaction was rolled back; no data was changed." if in_txn else ""),
                       err.status if err.status >= 400 else 500,
                       extra={"recovery_id": recovery_id, "recovery_status": final})


def list_jobs(page=1, size=25):
    page, size = max(1, int(page)), max(1, min(100, int(size)))
    return query_all("""SELECT r.recovery_id, r.source_job_id, r.safety_backup_job_id, r.scope, r.status,
                               r.rows_inserted, r.rows_deleted, r.verification_status, r.started_at,
                               r.finished_at, r.duration_ms, r.error_message, r.created_at, a.username AS requested_by
                          FROM recovery_jobs r JOIN admin_users a ON a.admin_id = r.requested_by
                         ORDER BY r.recovery_id DESC OFFSET :off ROWS FETCH NEXT :lim ROWS ONLY""",
                     {"off": (page - 1) * size, "lim": size})


def get_job(recovery_id):
    job = query_one("""SELECT r.recovery_id, r.source_job_id, r.safety_backup_job_id, r.scope, r.status,
                              r.rows_inserted, r.rows_deleted, r.verification_status, r.started_at,
                              r.finished_at, r.duration_ms, r.error_message, r.created_at,
                              a.username AS requested_by
                         FROM recovery_jobs r JOIN admin_users a ON a.admin_id = r.requested_by
                        WHERE r.recovery_id = :r""", {"r": int(recovery_id)})
    if not job:
        raise AppError("NOT_FOUND", "Recovery job not found.", 404)
    job["logs"] = query_all("""SELECT step_no, step_name, table_name, status, rows_affected, message, logged_at
                                 FROM recovery_logs WHERE recovery_id = :r ORDER BY step_no""",
                            {"r": int(recovery_id)})
    return job
