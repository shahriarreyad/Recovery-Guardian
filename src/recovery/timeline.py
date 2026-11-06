"""Recovery timeline: stored snapshots + incidents on one time axis.

Only stored snapshots are offered as recovery points. Selecting an
arbitrary timestamp returns the nearest valid snapshot at or before it.
"""
from datetime import datetime, timedelta

from src.database.errors import AppError
from src.database.pool import query_all, query_one

_BACKUP_SQL = """SELECT j.job_id, j.backup_type, j.status, j.label, j.started_at, j.finished_at, j.duration_ms,
                        j.error_message, m.total_records, m.integrity_status, m.file_size_bytes
                   FROM backup_jobs j LEFT JOIN backup_metadata m ON m.job_id = j.job_id"""
USABLE = "j.status = 'SUCCESS' AND m.integrity_status NOT IN ('CORRUPTED', 'MISSING', 'VERIFY_FAILED')"


def _parse(ts, name):
    try:
        return datetime.fromisoformat(str(ts).replace("Z", ""))
    except ValueError:
        raise AppError("VALIDATION_ERROR", f"{name} must be an ISO date/time.", 422)


def get_timeline(date_from=None, date_to=None):
    end = _parse(date_to, "to") if date_to else datetime.now() + timedelta(minutes=1)
    start = _parse(date_from, "from") if date_from else end - timedelta(days=7)
    p = {"a": start, "b": end}
    backups = query_all(_BACKUP_SQL + " WHERE j.started_at BETWEEN :a AND :b ORDER BY j.started_at", p)
    alerts = query_all("""SELECT alert_id, rule_code, severity, title, related_table, metric_value, status,
                                 detected_at, window_start
                            FROM system_alerts WHERE detected_at BETWEEN :a AND :b ORDER BY detected_at""", p)
    recoveries = query_all("""SELECT recovery_id, source_job_id, status, started_at, finished_at
                                FROM recovery_jobs WHERE started_at BETWEEN :a AND :b ORDER BY started_at""", p)
    return {"from": start, "to": end, "backups": backups, "alerts": alerts, "recoveries": recoveries,
            "note": "Recovery is available only to stored snapshots, not arbitrary timestamps."}


def _changes_since(ts):
    rows = query_all("""SELECT table_name, operation, COUNT(*) AS n FROM data_change_log
                         WHERE changed_at > :t GROUP BY table_name, operation ORDER BY table_name""", {"t": ts})
    total = {"I": 0, "U": 0, "D": 0}
    for r in rows:
        total[r["operation"]] += int(r["n"])
    return {"by_table": rows, "inserts": total["I"], "updates": total["U"], "deletes": total["D"]}


def nearest_snapshot(ts):
    t = _parse(ts, "ts")
    before = query_one(_BACKUP_SQL + f" WHERE {USABLE} AND j.started_at <= :t ORDER BY j.started_at DESC FETCH FIRST 1 ROWS ONLY", {"t": t})
    after = query_one(_BACKUP_SQL + f" WHERE {USABLE} AND j.started_at > :t ORDER BY j.started_at FETCH FIRST 1 ROWS ONLY", {"t": t})
    result = {"requested": t, "before": before, "after": after,
              "note": "Only stored snapshots can be restored. The snapshot at or before the selected time is the "
                      "recommended candidate when recovering from an incident that happened after it."}
    if before:
        result["before_tables"] = query_all("""SELECT table_name, row_count FROM backup_records WHERE job_id = :j
                                                ORDER BY backup_record_id""", {"j": before["job_id"]})
        result["changes_since_before"] = _changes_since(before["started_at"])
        result["incidents_since_before"] = query_all(
            """SELECT alert_id, rule_code, severity, title, detected_at FROM system_alerts
                WHERE detected_at > :t ORDER BY detected_at""", {"t": before["started_at"]})
    return result
