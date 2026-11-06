from flask import Blueprint, request

from src.api import arg_int, ok
from src.auth.service import current_user, login_required, role_required
from src.monitoring import alerts, anomaly, settings
from src.monitoring.audit import log_audit

bp = Blueprint("alerts", __name__, url_prefix="/api")


@bp.get("/alerts")
@login_required
def list_alerts():
    return ok(alerts.list_alerts(request.args.get("status"), request.args.get("severity"),
                                 arg_int("page", 1, 1), arg_int("size", 50, 1, 200)))


@bp.post("/alerts/<int:alert_id>/acknowledge")
@role_required("DBA")
def acknowledge(alert_id):
    res = alerts.set_status(alert_id, "ACKNOWLEDGED", current_user()["admin_id"])
    log_audit(current_user(), "ALERT_ACK", "SUCCESS", target_table="SYSTEM_ALERTS", target_id=alert_id)
    return ok(res)


@bp.post("/alerts/<int:alert_id>/resolve")
@role_required("DBA")
def resolve(alert_id):
    res = alerts.set_status(alert_id, "RESOLVED", current_user()["admin_id"])
    log_audit(current_user(), "ALERT_RESOLVE", "SUCCESS", target_table="SYSTEM_ALERTS", target_id=alert_id)
    return ok(res)


@bp.post("/anomaly/scan")
@role_required("DBA")
def scan():
    created = anomaly.run_detection()
    log_audit(current_user(), "ANOMALY_SCAN", "SUCCESS", affected_rows=len(created))
    return ok({"created": created})


@bp.get("/anomaly/rules")
@login_required
def rules():
    values = settings.get_all_values()
    return ok({"rules": anomaly.RULES,
               "thresholds": {k: v for k, v in values.items() if k.startswith("anomaly.")},
               "excluded_sessions": ["IMPORT:* (dataset imports)", "ARG_RESTORE:* (snapshot restores)"]})


@bp.get("/anomaly/stats")
@login_required
def stats():
    return ok(anomaly.stats())
