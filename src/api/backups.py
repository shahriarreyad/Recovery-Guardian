from flask import Blueprint, request, send_file

from src.api import arg_int, body, ok
from src.auth.service import current_user, login_required, role_required
from src.backup import integrity, scheduler, service
from src.monitoring import settings

bp = Blueprint("backups", __name__, url_prefix="/api/backups")


@bp.post("")
@role_required("DBA")
def create():
    label = str(body().get("label") or "")[:100]
    return ok(service.create_backup("MANUAL", current_user(), label), 201)


@bp.get("")
@login_required
def list_all():
    return ok(service.list_backups(request.args.get("status"), arg_int("page", 1, 1), arg_int("size", 25, 1, 200)))


@bp.get("/successful")
@login_required
def successful():
    return ok(service.successful_backups())


@bp.get("/<int:job_id>")
@login_required
def detail(job_id):
    return ok(service.get_backup(job_id))


@bp.post("/<int:job_id>/verify")
@role_required("DBA")
def verify(job_id):
    return ok(integrity.verify_backup(job_id, current_user()))


@bp.post("/verify-all")
@role_required("DBA")
def verify_all():
    return ok(integrity.verify_all(current_user()))


@bp.get("/<int:job_id>/download")
@role_required("SUPER_ADMIN")
def download(job_id):
    path, name = service.download_info(job_id, current_user())
    return send_file(path, as_attachment=True, download_name=name, mimetype="application/gzip")


@bp.get("/schedule")
@login_required
def get_schedule():
    return ok({"interval_minutes": settings.get("backup.interval_minutes"),
               "verify_interval_minutes": settings.get("backup.verify_interval_minutes"),
               "scheduler": scheduler.status()})


@bp.put("/schedule")
@role_required("DBA")
def put_schedule():
    data = body()
    values = {}
    if "interval_minutes" in data:
        values["backup.interval_minutes"] = data["interval_minutes"]
    if "verify_interval_minutes" in data:
        values["backup.verify_interval_minutes"] = data["verify_interval_minutes"]
    settings.update_settings(values, current_user()["admin_id"])
    return ok({"scheduler": scheduler.apply_schedule()})
