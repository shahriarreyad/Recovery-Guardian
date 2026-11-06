from flask import Blueprint

from src.api import body, ok
from src.ai import assistant
from src.auth.service import current_user, login_required

bp = Blueprint("ai", __name__, url_prefix="/api/ai")


@bp.post("/ask")
@login_required
def ask():
    return ok(assistant.ask(body().get("question"), current_user()))


@bp.get("/status")
@login_required
def status():
    return ok(assistant.status())
