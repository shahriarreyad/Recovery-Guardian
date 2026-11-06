from flask import Blueprint

from src.api import arg_int, ok
from src.auth.service import login_required
from src.database.pool import health_check
from src.monitoring import dashboard

bp = Blueprint("dashboard", __name__, url_prefix="/api")


@bp.get("/health/db")
@login_required
def db_health():
    return ok(health_check())


@bp.get("/dashboard/summary")
@login_required
def summary():
    return ok(dashboard.get_summary())


@bp.get("/dashboard/activity")
@login_required
def activity():
    return ok(dashboard.get_activity(arg_int("days", 7, 1, 90)))
