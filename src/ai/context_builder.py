"""Builds the READ-ONLY metadata context sent to the AI.

Only fixed, pre-written queries run here; the AI never writes SQL.
No personal data (names, emails, phones, payments) is included - only
counts, IDs, statuses and timestamps.
"""
import re

from src.database.pool import query_all
from src.database.repository import table_counts

_SAFE = re.compile(r"[^A-Za-z0-9 _.,:#()/\-]")


def _clean(text, limit=160):
    """User-controlled strings (labels, file names) are reduced to plain characters."""
    if text is None:
        return None
    return _SAFE.sub("", str(text))[:limit]


def _iso(v):
    return v.isoformat(timespec="seconds") if hasattr(v, "isoformat") else v


def build_context():
    backups = query_all("""SELECT j.job_id, j.backup_type, j.status, j.started_at, j.duration_ms, j.error_message,
                                  m.total_records, m.integrity_status, m.file_size_bytes
                             FROM backup_jobs j LEFT JOIN backup_metadata m ON m.job_id = j.job_id
                            ORDER BY j.job_id DESC FETCH FIRST 12 ROWS ONLY""")
    recoveries = query_all("""SELECT recovery_id, source_job_id, safety_backup_job_id, status, rows_inserted,
                                     rows_deleted, verification_status, started_at, duration_ms, error_message
                                FROM recovery_jobs WHERE status <> 'EXPIRED'
                               ORDER BY recovery_id DESC FETCH FIRST 5 ROWS ONLY""")
    alerts = query_all("""SELECT alert_id, rule_code, severity, title, related_table, related_job_id,
                                 metric_value, threshold_value, status, window_start, detected_at
                            FROM system_alerts ORDER BY alert_id DESC FETCH FIRST 12 ROWS ONLY""")
    changes = query_all("""SELECT table_name, operation, COUNT(*) AS n,
                                  MIN(changed_at) AS first_at, MAX(changed_at) AS last_at
                             FROM data_change_log WHERE changed_at >= SYSTIMESTAMP - INTERVAL '72' HOUR
                            GROUP BY table_name, operation ORDER BY table_name, operation""")
    hourly = query_all("""SELECT TO_CHAR(TRUNC(changed_at, 'HH24'), 'YYYY-MM-DD"T"HH24') AS hour, operation,
                                 COUNT(*) AS n
                            FROM data_change_log WHERE changed_at >= SYSTIMESTAMP - INTERVAL '24' HOUR
                           GROUP BY TRUNC(changed_at, 'HH24'), operation ORDER BY 1""")
    imports = query_all("""SELECT i.import_id, i.target_table, i.status, i.total_rows, i.inserted_rows,
                                  i.skipped_duplicates, i.error_rows, i.finished_at, f.source_name, f.original_filename
                             FROM dataset_imports i JOIN dataset_files f ON f.file_id = i.file_id
                            WHERE i.status <> 'DRAFT' ORDER BY i.import_id DESC FETCH FIRST 8 ROWS ONLY""")
    imported_totals = query_all("""SELECT target_table, SUM(inserted_rows) AS rows_imported, COUNT(*) AS imports
                                     FROM dataset_imports WHERE status IN ('SUCCESS', 'PARTIAL')
                                    GROUP BY target_table""")
    failed_logins = query_all("""SELECT COUNT(*) AS n FROM audit_logs WHERE operation = 'LOGIN_FAILED'
                                  AND created_at >= SYSTIMESTAMP - INTERVAL '24' HOUR""")

    return {
        "table_row_counts": table_counts(),
        "recent_backups_newest_first": [{
            "backup_id": b["job_id"], "type": b["backup_type"], "status": b["status"],
            "started_at": _iso(b["started_at"]), "duration_ms": b["duration_ms"],
            "total_records": b["total_records"], "integrity_status": b["integrity_status"],
            "size_bytes": b["file_size_bytes"], "error": _clean(b["error_message"], 200)} for b in backups],
        "recent_recoveries": [{
            "recovery_id": r["recovery_id"], "restored_from_backup": r["source_job_id"],
            "safety_backup": r["safety_backup_job_id"], "status": r["status"],
            "rows_inserted": r["rows_inserted"], "rows_deleted": r["rows_deleted"],
            "verification": r["verification_status"], "started_at": _iso(r["started_at"]),
            "duration_ms": r["duration_ms"], "error": _clean(r["error_message"], 200)} for r in recoveries],
        "recent_alerts": [{
            "alert_id": a["alert_id"], "rule": a["rule_code"], "severity": a["severity"],
            "title": _clean(a["title"]), "table": a["related_table"], "backup_id": a["related_job_id"],
            "observed": a["metric_value"], "threshold": a["threshold_value"], "status": a["status"],
            "window_start": _iso(a["window_start"]), "detected_at": _iso(a["detected_at"])} for a in alerts],
        "changes_last_72h": [{"table": c["table_name"], "op": c["operation"], "count": int(c["n"]),
                              "first_at": _iso(c["first_at"]), "last_at": _iso(c["last_at"])} for c in changes],
        "hourly_changes_last_24h": [{"hour": h["hour"], "op": h["operation"], "count": int(h["n"])} for h in hourly],
        "recent_dataset_imports": [{
            "import_id": i["import_id"], "target_table": i["target_table"], "status": i["status"],
            "total_rows": i["total_rows"], "inserted": i["inserted_rows"], "skipped_duplicates": i["skipped_duplicates"],
            "error_rows": i["error_rows"], "finished_at": _iso(i["finished_at"]),
            "source": _clean(i["source_name"]), "file": _clean(i["original_filename"])} for i in imports],
        "imported_rows_by_table": {r["target_table"]: {"rows": int(r["rows_imported"] or 0), "imports": int(r["imports"])}
                                   for r in imported_totals},
        "failed_logins_24h": int(failed_logins[0]["n"]) if failed_logins else 0,
        "legend": {"op": {"I": "insert", "U": "update", "D": "delete"},
                   "recovery_type": "application-level snapshot restore (not Oracle RMAN PITR)"},
    }
