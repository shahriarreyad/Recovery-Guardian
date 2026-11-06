from flask import Blueprint

from config import Config
from src.api import body, ok
from src.auth.service import current_user, login_required, role_required
from src.backup import scheduler
from src.monitoring import settings
from src.monitoring.audit import log_audit
from src.notifications import mailer

bp = Blueprint("settings", __name__, url_prefix="/api/settings")


@bp.get("")
@login_required
def get_settings():
    return ok({"settings": settings.list_settings(), "scheduler": scheduler.status(),
               "environment": {"mail_provider": Config.MAIL_PROVIDER, "gemini_configured": bool(Config.GEMINI_API_KEY),
                               "gemini_model": Config.GEMINI_MODEL, "demo_mode": Config.DEMO_MODE,
                               "max_upload_mb": Config.MAX_UPLOAD_MB, "oracle_dsn": Config.ORACLE_DSN,
                               "fault_injection": Config.FAULT_INJECTION or None}})


@bp.put("")
@role_required("SUPER_ADMIN")
def put_settings():
    changed = settings.update_settings(body().get("values") or {}, current_user()["admin_id"])
    log_audit(current_user(), "SETTINGS_UPDATE", "SUCCESS", target_table="SYSTEM_SETTINGS",
              details="keys=" + ",".join(changed))
    return ok({"updated": changed, "scheduler": scheduler.apply_schedule()})


@bp.get("/notifications")
@login_required
def get_notifications():
    return ok({"preferences": mailer.get_preferences(current_user()["admin_id"]),
               "recent": mailer.recent_log(15), "provider": Config.MAIL_PROVIDER})


@bp.put("/notifications")
@login_required
def put_notifications():
    prefs = mailer.update_preferences(current_user()["admin_id"], body().get("preferences"))
    log_audit(current_user(), "NOTIFICATION_PREFS", "SUCCESS")
    return ok({"preferences": prefs})


@bp.post("/notifications/test")
@role_required("DBA")
def test_email():
    return ok(mailer.send_test(current_user().get("email")))
