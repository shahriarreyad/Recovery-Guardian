from flask import Blueprint, request

from src.api import arg_int, body, ok
from src.auth.service import current_user, login_required, role_required
from src.database.errors import AppError
from src.recovery import preview, restore, timeline

bp = Blueprint("recovery", __name__, url_prefix="/api/recovery")


@bp.get("/timeline")
@login_required
def get_timeline():
    return ok(timeline.get_timeline(request.args.get("from"), request.args.get("to")))


@bp.get("/nearest")
@login_required
def nearest():
    ts = request.args.get("ts")
    if not ts:
        raise AppError("VALIDATION_ERROR", "ts is required.", 422)
    return ok(timeline.nearest_snapshot(ts))


@bp.post("/preview")
@role_required("DBA")
def create_preview():
    data = body()
    try:
        backup_id = int(data.get("backup_id"))
    except (TypeError, ValueError):
        raise AppError("VALIDATION_ERROR", "backup_id is required.", 422)
    return ok(preview.build_preview(backup_id, current_user()))


@bp.get("/preview/<int:rid>/rows")
@role_required("DBA")
def preview_rows(rid):
    return ok(preview.preview_rows(rid, request.args.get("table", ""), request.args.get("kind", "insert")))


@bp.post("/<int:rid>/cancel")
@role_required("DBA")
def cancel(rid):
    return ok(preview.cancel(rid, current_user()))


@bp.post("/execute")
@role_required("DBA")
def execute():
    data = body()
    try:
        rid = int(data.get("recovery_id"))
    except (TypeError, ValueError):
        raise AppError("VALIDATION_ERROR", "recovery_id is required.", 422)
    return ok(restore.execute_restore(rid, data.get("confirm_token"), data.get("confirm_text"),
                                      data.get("password"), current_user()))


@bp.get("/jobs")
@login_required
def jobs():
    return ok(restore.list_jobs(arg_int("page", 1, 1), arg_int("size", 25, 1, 100)))


@bp.get("/jobs/<int:rid>")
@login_required
def job(rid):
    return ok(restore.get_job(rid))


@bp.get("/integrity-check")
@login_required
def integrity_check():
    return ok(restore.orphan_report())
