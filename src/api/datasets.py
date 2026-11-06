from flask import Blueprint, request

from src.api import arg_int, body, ok
from src.auth.service import current_user, login_required, role_required
from src.database.errors import AppError
from src.dataset import importer

bp = Blueprint("datasets", __name__, url_prefix="/api/datasets")


@bp.post("/upload")
@role_required("DBA")
def upload():
    f = request.files.get("file")
    if not f or not f.filename:
        raise AppError("VALIDATION_ERROR", "Choose a file to upload.", 422)
    return ok(importer.upload(f, request.form.get("source_name"), request.form.get("sheet"), current_user()), 201)


@bp.get("")
@login_required
def files():
    return ok(importer.list_files())


@bp.get("/targets")
@login_required
def targets():
    return ok(importer.targets())


@bp.get("/sample-schemas/status")
@login_required
def sample_schemas():
    return ok(importer.sample_schema_status())


@bp.get("/<int:file_id>/preview")
@login_required
def preview(file_id):
    return ok(importer.get_preview(file_id))


@bp.delete("/<int:file_id>")
@role_required("DBA")
def delete_file(file_id):
    return ok(importer.delete_file(file_id, current_user()))


@bp.post("/<int:file_id>/suggest-mapping")
@role_required("DBA")
def suggest(file_id):
    data = body()
    return ok(importer.suggest_mapping(file_id, data.get("target_table"), (data.get("date_order") or "YMD").upper(),
                                       current_user()))


@bp.get("/imports")
@login_required
def imports():
    return ok(importer.list_imports(arg_int("page", 1, 1), arg_int("size", 25, 1, 100)))


@bp.get("/imports/<int:import_id>")
@login_required
def get_import(import_id):
    return ok(importer.get_import(import_id))


@bp.put("/imports/<int:import_id>/mapping")
@role_required("DBA")
def mapping(import_id):
    data = body()
    order = (data.get("date_order") or "").upper() or None
    return ok(importer.update_mapping(import_id, data.get("mappings"), order, current_user()))


@bp.post("/imports/<int:import_id>/validate")
@role_required("DBA")
def validate(import_id):
    return ok(importer.validate_import(import_id, current_user()))


@bp.post("/imports/<int:import_id>/execute")
@role_required("DBA")
def execute(import_id):
    data = body()
    return ok(importer.execute_import(import_id, (data.get("mode") or "STRICT").upper(), data.get("confirm"),
                                      current_user()))


@bp.get("/imports/<int:import_id>/errors")
@login_required
def errors(import_id):
    return ok(importer.list_errors(import_id, arg_int("page", 1, 1), arg_int("size", 50, 1, 200)))


@bp.get("/imports/<int:import_id>/records")
@login_required
def records(import_id):
    return ok(importer.import_records(import_id, arg_int("page", 1, 1), arg_int("size", 20, 1, 100)))


@bp.get("/imports/<int:import_id>/revert-preview")
@role_required("DBA")
def revert_preview(import_id):
    return ok(importer.revert_preview(import_id))


@bp.delete("/imports/<int:import_id>")
@role_required("DBA")
def revert(import_id):
    return ok(importer.revert(import_id, body().get("confirm_text"), current_user()))
