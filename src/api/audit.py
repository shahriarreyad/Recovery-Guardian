from flask import Blueprint, request

from src.api import arg_int, ok
from src.auth.service import role_required
from src.monitoring.audit import list_audit

bp = Blueprint("audit", __name__, url_prefix="/api/audit")


@bp.get("")
@role_required("DBA")
def audit():
    a = request.args
    return ok(list_audit(arg_int("page", 1, 1), arg_int("size", 50, 1, 200), a.get("op"), a.get("user"),
                         a.get("status"), a.get("from"), a.get("to")))
