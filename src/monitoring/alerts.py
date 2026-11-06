"""SYSTEM_ALERTS: create (with de-duplication), list, acknowledge, resolve."""
import logging

from src.database.errors import AppError
from src.database.pool import get_connection, insert_returning, query_all, query_one, query_value, execute

log = logging.getLogger(__name__)

# rule -> notification event type
RULE_EVENTS = {
    "MASS_DELETE": "MASS_DELETE",
    "BACKUP_FAILED": "BACKUP_FAILED",
    "BACKUP_FAIL_STREAK": "BACKUP_FAILED",
    "BACKUP_CORRUPTED": "BACKUP_CORRUPTED",
    "RECOVERY_DONE": "RECOVERY_DONE",
}


def create_alert(rule_code, severity, title, message=None, related_table=None, related_job_id=None,
                 metric_value=None, threshold_value=None, window_start=None, window_end=None,
                 dedup_minutes=30, notify=True):
    """Insert an alert unless an OPEN alert for the same rule/table/job exists
    within dedup_minutes. Returns alert_id or None when de-duplicated."""
    existing = query_value(
        """SELECT MAX(alert_id) FROM system_alerts
            WHERE rule_code = :r AND status = 'OPEN'
              AND NVL(related_table, '-') = NVL(:t, '-')
              AND NVL(related_job_id, -1) = NVL(:j, -1)
              AND detected_at >= SYSTIMESTAMP - NUMTODSINTERVAL(:m, 'MINUTE')""",
        {"r": rule_code, "t": related_table, "j": related_job_id, "m": dedup_minutes})
    if existing:
        return None
    with get_connection("APP:alerts") as conn:
        alert_id = insert_returning(
            """INSERT INTO system_alerts (rule_code, severity, title, message, related_table, related_job_id,
                                          metric_value, threshold_value, window_start, window_end)
               VALUES (:r, :s, :ti, :msg, :t, :j, :mv, :tv, :ws, :we) RETURNING alert_id INTO :new_id""",
            {"r": rule_code, "s": severity, "ti": title[:150], "msg": (message or "")[:1000] or None,
             "t": related_table, "j": related_job_id, "mv": metric_value, "tv": threshold_value,
             "ws": window_start, "we": window_end}, conn)
        conn.commit()
    log.warning("ALERT %s [%s] %s", rule_code, severity, title)
    if notify:
        event = RULE_EVENTS.get(rule_code) or ("CRITICAL_ALERT" if severity == "CRITICAL" else None)
        if event:
            from src.notifications.mailer import notify_event
            notify_event(event, f"[{severity}] {title}", _alert_body(title, message, related_table,
                                                                     metric_value, threshold_value), alert_id)
    return alert_id


def _alert_body(title, message, table, metric, threshold):
    lines = [title, ""]
    if message:
        lines.append(message)
    if table:
        lines.append(f"Table: {table}")
    if metric is not None:
        lines.append(f"Observed value: {metric}" + (f" (threshold {threshold})" if threshold is not None else ""))
    lines += ["", "Open the Recovery Guardian dashboard to review and acknowledge this alert.",
              "No automatic recovery has been performed."]
    return "\n".join(lines)


def list_alerts(status=None, severity=None, page=1, size=50):
    where, p = [], {}
    if status:
        where.append("a.status = :st")
        p["st"] = status.upper()
    if severity:
        where.append("a.severity = :sv")
        p["sv"] = severity.upper()
    w = (" WHERE " + " AND ".join(where)) if where else ""
    page, size = max(1, int(page)), max(1, min(200, int(size)))
    total = query_value(f"SELECT COUNT(*) FROM system_alerts a{w}", p)
    rows = query_all(
        f"""SELECT a.alert_id, a.rule_code, a.severity, a.title, a.message, a.related_table, a.related_job_id,
                   a.metric_value, a.threshold_value, a.window_start, a.window_end, a.status, a.email_sent,
                   a.detected_at, a.acknowledged_at, u.username AS acknowledged_by
              FROM system_alerts a LEFT JOIN admin_users u ON u.admin_id = a.acknowledged_by{w}
             ORDER BY a.alert_id DESC OFFSET :off ROWS FETCH NEXT :lim ROWS ONLY""",
        dict(p, off=(page - 1) * size, lim=size))
    counts = query_all("SELECT severity, COUNT(*) AS n FROM system_alerts WHERE status = 'OPEN' GROUP BY severity")
    return {"page": page, "size": size, "total": int(total or 0), "rows": rows,
            "open_by_severity": {r["severity"]: int(r["n"]) for r in counts}}


def set_status(alert_id, new_status, admin_id):
    row = query_one("SELECT status FROM system_alerts WHERE alert_id = :id", {"id": int(alert_id)})
    if not row:
        raise AppError("NOT_FOUND", "Alert not found.", 404)
    if row["status"] == "RESOLVED":
        raise AppError("INVALID_STATE", "Alert is already resolved.", 409)
    execute("""UPDATE system_alerts SET status = :s, acknowledged_by = NVL(acknowledged_by, :a),
                      acknowledged_at = NVL(acknowledged_at, SYSTIMESTAMP)
                WHERE alert_id = :id""", {"s": new_status, "a": admin_id, "id": int(alert_id)})
    return {"alert_id": int(alert_id), "status": new_status}
