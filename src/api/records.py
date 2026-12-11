from flask import Blueprint, request

from src.api import arg_int, body, ok
from src.auth.service import current_user, login_required, role_required
from src.database import repository, table_registry

bp = Blueprint("records", __name__, url_prefix="/api")


@bp.get("/records/meta")
@login_required
def meta():
    return ok(table_registry.public_metadata())


@bp.get("/records/<table>")
@login_required
def list_rows(table):
    return ok(repository.list_rows(table, arg_int("page", 1, 1), arg_int("size", 20, 1, 100),
                                   request.args.get("q"), request.args.get("sort"), request.args.get("order", "asc"),
                                   field=request.args.get("field") or None))


@bp.get("/records/<table>/<int:pk>")
@login_required
def get_row(table, pk):
    return ok(repository.get_row(table, pk))


@bp.post("/records/<table>")
@role_required("DBA")
def create(table):
    return ok(repository.insert_row(table, body(), current_user()), 201)


@bp.put("/records/<table>/<int:pk>")
@role_required("DBA")
def update(table, pk):
    return ok(repository.update_row(table, pk, body(), current_user()))


@bp.delete("/records/<table>/<int:pk>")
@role_required("DBA")
def delete(table, pk):
    return ok(repository.delete_row(table, pk, current_user()))


@bp.get("/lookups/<table>")
@login_required
def lookup(table):
    return ok(repository.lookup(table, request.args.get("q"), arg_int("limit", 50, 1, 500)))
