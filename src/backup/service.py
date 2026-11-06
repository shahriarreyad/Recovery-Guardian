"""Application-level snapshot backups.

IMPORTANT (honest scope): this is a LOGICAL snapshot of the application
tables, taken inside a READ ONLY transaction so every table is read as of
the same moment (Oracle read consistency). It is NOT an Oracle physical
backup: no datafiles, control files, redo logs, users or privileges. For
physical backups and true point-in-time recovery see docs/rman_pitr_lab.md.
"""
import gzip
import hashlib
import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path

import oracledb

from config import Config
from src.backup import snapshot as snap
from src.database import table_registry as reg
from src.database.errors import AppError, map_oracle_error
from src.database.pool import get_connection, insert_returning, query_all, query_one, query_value, execute
from src.monitoring.audit import log_audit, sanitize

log = logging.getLogger(__name__)

BACKUP_TYPES = ("MANUAL", "SCHEDULED", "PRE_RESTORE", "PRE_IMPORT")


def backup_path(file_name):
    """Resolve a stored backup file name safely inside BACKUP_DIR."""
    base = Path(Config.BACKUP_DIR).resolve()
    p = (base / file_name).resolve()
    if base not in p.parents:
        raise AppError("FORBIDDEN", "Invalid backup path.", 403)
    return p


def _start_job(backup_type, admin_id, label):
    try:
        with get_connection("APP:backup") as conn:
            job_id = insert_returning(
                """INSERT INTO backup_jobs (backup_type, status, label, triggered_by)
                   VALUES (:t, 'RUNNING', :l, :a) RETURNING job_id INTO :new_id""",
                {"t": backup_type, "l": (label or "")[:100] or None, "a": admin_id}, conn)
            conn.commit()
            return job_id
    except AppError as err:
        if err.code == "DUPLICATE":
            raise AppError("BACKUP_IN_PROGRESS", "Another backup is already running.", 409)
        raise


SNAPSHOT_ATTEMPTS = 3
SNAPSHOT_RETRY_SECONDS = 3


def _write_snapshot(job_id, backup_type, path):
    """Read every table in ONE read-only transaction and write the JSONL.gz file."""
    per_table = []
    with get_connection(f"APP:backup:{job_id}") as conn:
        with conn.cursor() as cur:
            # Every following SELECT sees the database as of this moment.
            cur.execute("SET TRANSACTION READ ONLY")
            header = {"type": "header", "backup_id": job_id, "schema_version": reg.SCHEMA_VERSION,
                      "created_at": datetime.now().isoformat(timespec="seconds"),
                      "backup_type": backup_type, "tables": reg.TABLE_ORDER,
                      "note": "Application-level logical snapshot (not an Oracle physical backup)"}
            with gzip.open(path, "wt", encoding="utf-8", compresslevel=6) as out:
                out.write(json.dumps(header, sort_keys=True) + "\n")
                for table in reg.TABLE_ORDER:
                    h = hashlib.sha256()
                    n = 0
                    for rec in snap.iter_table(cur, table):
                        h.update(snap.canonical_line(rec).encode("utf-8") + b"\n")
                        out.write(json.dumps({"t": table, "r": rec}, sort_keys=True,
                                             separators=(",", ":"), ensure_ascii=False) + "\n")
                        n += 1
                    per_table.append({"table": table, "rows": n, "checksum": h.hexdigest()})
        conn.commit()  # ends the read-only transaction
    return per_table


def create_backup(backup_type="MANUAL", user=None, label=None):
    if backup_type not in BACKUP_TYPES:
        raise AppError("VALIDATION_ERROR", "Invalid backup type.", 422)
    admin_id = (user or {}).get("admin_id")
    job_id = _start_job(backup_type, admin_id, label)
    started = time.perf_counter()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_name = f"backup_{job_id}_{stamp}.jsonl.gz"
    path = backup_path(file_name)
    per_table = []
    try:
        if Config.FAULT_INJECTION == "backup_write":
            raise OSError("Fault injection: simulated backup write failure")

        for attempt in range(1, SNAPSHOT_ATTEMPTS + 1):
            try:
                per_table = _write_snapshot(job_id, backup_type, path)
                break
            except oracledb.Error as exc:
                # ORA-01466: a table was altered (DDL) after the read-only transaction began.
                # Transient: wait for a newer SCN and take the snapshot again.
                code = getattr(exc.args[0], "full_code", "")
                if code != "ORA-01466" or attempt == SNAPSHOT_ATTEMPTS:
                    raise
                log.warning("Backup %s: ORA-01466 on attempt %d, retrying", job_id, attempt)
                time.sleep(SNAPSHOT_RETRY_SECONDS)

        file_sha = snap.sha256_file(path)
        size = path.stat().st_size
        total = sum(t["rows"] for t in per_table)
        duration = int((time.perf_counter() - started) * 1000)

        with get_connection("APP:backup") as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO backup_metadata (job_id, file_name, file_size_bytes, file_format, sha256,
                                                            total_records, schema_version, integrity_status,
                                                            last_verified_at)
                               VALUES (:j, :f, :s, 'JSONL_GZ', :h, :n, :v, 'VERIFIED', SYSTIMESTAMP)""",
                            {"j": job_id, "f": file_name, "s": size, "h": file_sha, "n": total,
                             "v": reg.SCHEMA_VERSION})
                cur.executemany("""INSERT INTO backup_records (job_id, table_name, row_count, table_checksum)
                                   VALUES (:1, :2, :3, :4)""",
                                [(job_id, t["table"], t["rows"], t["checksum"]) for t in per_table])
                cur.execute("""UPDATE backup_jobs SET status = 'SUCCESS', finished_at = SYSTIMESTAMP, duration_ms = :d
                                WHERE job_id = :j""", {"d": duration, "j": job_id})
            conn.commit()

        log_audit(user, "BACKUP_CREATE", "SUCCESS", target_table="BACKUP_JOBS", target_id=job_id,
                  affected_rows=total, duration_ms=duration, details=f"type={backup_type} size={size}")
        return {"job_id": job_id, "status": "SUCCESS", "backup_type": backup_type, "duration_ms": duration,
                "file_name": file_name, "file_size_bytes": size, "sha256": file_sha, "total_records": total,
                "tables": [{"table": t["table"], "rows": t["rows"]} for t in per_table]}

    except Exception as exc:
        duration = int((time.perf_counter() - started) * 1000)
        if isinstance(exc, oracledb.Error):
            err = map_oracle_error(exc)
            ora = getattr(exc.args[0], "full_code", "") if exc.args else ""
            reason = f"{err.code} ({ora}): {err.message}" if ora else f"{err.code}: {err.message}"
        elif isinstance(exc, AppError):
            reason = f"{exc.code}: {exc.message}"
        else:
            reason = f"{type(exc).__name__}: {exc}"
        reason = sanitize(reason, 1000)
        log.error("Backup %s failed: %s", job_id, reason)
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass
        try:
            execute("""UPDATE backup_jobs SET status = 'FAILED', finished_at = SYSTIMESTAMP, duration_ms = :d,
                              error_message = :e WHERE job_id = :j""",
                    {"d": duration, "e": reason, "j": job_id}, client_id="APP:backup")
        except AppError:
            log.error("Could not mark backup %s as FAILED", job_id)
        log_audit(user, "BACKUP_CREATE", "FAILED", target_table="BACKUP_JOBS", target_id=job_id,
                  duration_ms=duration, details=reason)
        try:
            from src.monitoring.alerts import create_alert
            from src.monitoring.anomaly import check_backup_rules
            create_alert("BACKUP_FAILED", "CRITICAL", f"Backup #{job_id} failed", reason,
                         related_job_id=job_id, dedup_minutes=1)
            check_backup_rules()
        except AppError:
            pass
        raise AppError("BACKUP_FAILED", f"Backup #{job_id} failed. See the backup history for details.", 500,
                       extra={"job_id": job_id})


_LIST_SQL = """
SELECT j.job_id, j.backup_type, j.status, j.label, j.started_at, j.finished_at, j.duration_ms, j.error_message,
       a.username AS triggered_by, m.file_name, m.file_size_bytes, m.sha256, m.total_records,
       m.schema_version, m.integrity_status, m.last_verified_at
  FROM backup_jobs j
  LEFT JOIN backup_metadata m ON m.job_id = j.job_id
  LEFT JOIN admin_users a ON a.admin_id = j.triggered_by
"""


def list_backups(status=None, page=1, size=25):
    where, p = "", {}
    if status:
        where = " WHERE j.status = :st"
        p["st"] = status.upper()
    page, size = max(1, int(page)), max(1, min(200, int(size)))
    total = query_value(f"SELECT COUNT(*) FROM backup_jobs j{where}", p)
    rows = query_all(_LIST_SQL + where + " ORDER BY j.job_id DESC OFFSET :off ROWS FETCH NEXT :lim ROWS ONLY",
                     dict(p, off=(page - 1) * size, lim=size))
    stats = query_one("""SELECT COUNT(*) AS total,
                                SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) AS success,
                                SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) AS failed
                           FROM backup_jobs""")
    return {"page": page, "size": size, "total": int(total or 0), "rows": rows, "stats": stats}


def get_backup(job_id):
    row = query_one(_LIST_SQL + " WHERE j.job_id = :j", {"j": int(job_id)})
    if not row:
        raise AppError("NOT_FOUND", f"Backup #{job_id} not found.", 404)
    row["tables"] = query_all("""SELECT table_name, row_count, table_checksum FROM backup_records
                                  WHERE job_id = :j ORDER BY backup_record_id""", {"j": int(job_id)})
    return row


def successful_backups(limit=200):
    return query_all(_LIST_SQL + " WHERE j.status = 'SUCCESS' ORDER BY j.job_id DESC FETCH FIRST :n ROWS ONLY",
                     {"n": int(limit)})


def download_info(job_id, user):
    b = get_backup(job_id)
    if b["status"] != "SUCCESS" or not b["file_name"]:
        raise AppError("NOT_AVAILABLE", "Only successful backups can be downloaded.", 409)
    path = backup_path(b["file_name"])
    if not path.exists():
        raise AppError("MISSING", "The backup file is missing from storage.", 410)
    log_audit(user, "BACKUP_DOWNLOAD", "SUCCESS", target_table="BACKUP_JOBS", target_id=job_id)
    return path, b["file_name"]


def mark_stale_running():
    """On startup: jobs left RUNNING by a crash are marked FAILED."""
    try:
        execute("""UPDATE backup_jobs SET status = 'FAILED', finished_at = SYSTIMESTAMP,
                          error_message = 'Interrupted (application stopped during backup)'
                    WHERE status = 'RUNNING' AND started_at < SYSTIMESTAMP - INTERVAL '30' MINUTE""",
                client_id="APP:startup")
        execute("""UPDATE recovery_jobs SET status = 'FAILED', finished_at = SYSTIMESTAMP,
                          error_message = 'Interrupted (application stopped during recovery)'
                    WHERE status = 'RUNNING' AND started_at < SYSTIMESTAMP - INTERVAL '30' MINUTE""",
                client_id="APP:startup")
        execute("""UPDATE dataset_imports SET status = 'FAILED', finished_at = SYSTIMESTAMP,
                          error_message = 'Interrupted (application stopped during import)'
                    WHERE status = 'IMPORTING' AND started_at < SYSTIMESTAMP - INTERVAL '30' MINUTE""",
                client_id="APP:startup")
    except AppError as err:
        log.warning("Startup cleanup skipped: %s", err.message)
    except Exception as exc:  # pragma: no cover
        log.warning("Startup cleanup skipped: %s", exc)
    return True


def file_exists(file_name):
    try:
        return os.path.exists(backup_path(file_name))
    except AppError:
        return False
