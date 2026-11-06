"""Dashboard statistics - every number comes from an Oracle query."""
from src.database.pool import health_check, query_all, query_one
from src.database.repository import table_counts


def get_summary():
    db = health_check()
    if not db["connected"]:
        return {"database": db}
    counts = table_counts()
    backups = query_one("""SELECT COUNT(*) AS total,
                                  SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) AS success,
                                  SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) AS failed,
                                  SUM(CASE WHEN status = 'RUNNING' THEN 1 ELSE 0 END) AS running
                             FROM backup_jobs""")
    integrity = query_all("SELECT integrity_status, COUNT(*) AS n FROM backup_metadata GROUP BY integrity_status")
    last_ok = query_one("""SELECT j.job_id, j.backup_type, j.started_at, j.duration_ms, m.total_records,
                                  m.file_size_bytes, m.integrity_status
                             FROM backup_jobs j JOIN backup_metadata m ON m.job_id = j.job_id
                            WHERE j.status = 'SUCCESS' ORDER BY j.job_id DESC FETCH FIRST 1 ROWS ONLY""")
    recoveries = query_all("""SELECT r.recovery_id, r.source_job_id, r.status, r.rows_inserted, r.duration_ms,
                                     r.verification_status, r.started_at, a.username AS requested_by
                                FROM recovery_jobs r JOIN admin_users a ON a.admin_id = r.requested_by
                               WHERE r.status NOT IN ('EXPIRED', 'PREVIEWED', 'CANCELLED')
                               ORDER BY r.recovery_id DESC FETCH FIRST 5 ROWS ONLY""")
    alerts = query_all("""SELECT alert_id, rule_code, severity, title, related_table, detected_at
                            FROM system_alerts WHERE status = 'OPEN'
                           ORDER BY CASE severity WHEN 'CRITICAL' THEN 1 WHEN 'WARNING' THEN 2 ELSE 3 END,
                                    alert_id DESC FETCH FIRST 6 ROWS ONLY""")
    open_alerts = query_one("SELECT COUNT(*) AS n FROM system_alerts WHERE status = 'OPEN'")
    imports = query_one("""SELECT COUNT(*) AS n, NVL(SUM(inserted_rows), 0) AS rows_imported FROM dataset_imports
                            WHERE status IN ('SUCCESS', 'PARTIAL')""")
    return {
        "database": db,
        "table_counts": counts,
        "total_records": sum(counts.values()),
        "backups": {k: int(v or 0) for k, v in backups.items()},
        "integrity": {r["integrity_status"]: int(r["n"]) for r in integrity},
        "last_successful_backup": last_ok,
        "recent_recoveries": recoveries,
        "active_alerts": alerts,
        "open_alert_count": int(open_alerts["n"]),
        "imports": {"count": int(imports["n"]), "rows": int(imports["rows_imported"])},
    }


def get_activity(days=7):
    days = max(1, min(90, int(days)))
    changes = query_all("""SELECT TO_CHAR(TRUNC(changed_at), 'YYYY-MM-DD') AS day, operation, COUNT(*) AS n
                             FROM data_change_log WHERE changed_at >= TRUNC(SYSDATE) - :d + 1
                            GROUP BY TRUNC(changed_at), operation ORDER BY 1""", {"d": days})
    backups = query_all("""SELECT TO_CHAR(TRUNC(started_at), 'YYYY-MM-DD') AS day, status, COUNT(*) AS n
                             FROM backup_jobs WHERE started_at >= TRUNC(SYSDATE) - :d + 1
                            GROUP BY TRUNC(started_at), status ORDER BY 1""", {"d": days})
    by_table = query_all("""SELECT table_name, operation, COUNT(*) AS n FROM data_change_log
                             WHERE changed_at >= TRUNC(SYSDATE) - :d + 1
                             GROUP BY table_name, operation ORDER BY table_name""", {"d": days})
    return {"days": days, "changes": changes, "backups": backups, "by_table": by_table}
