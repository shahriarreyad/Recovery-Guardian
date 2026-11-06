from flask import Blueprint, session
from flask_wtf.csrf import generate_csrf

from src.api import body, ok
from src.auth.service import authenticate, current_user, login_required, start_session
from src.monitoring.audit import log_audit

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@bp.get("/csrf")
def csrf():
    return ok({"csrf_token": generate_csrf()})


@bp.post("/login")
def login():
    data = body()
    user = authenticate(data.get("username"), data.get("password"))
    start_session(user)
    return ok({"username": user["username"], "role": user["role"], "email": user["email"],
               "csrf_token": generate_csrf()})


@bp.post("/logout")
@login_required
def logout():
    log_audit(current_user(), "LOGOUT", "SUCCESS")
    session.clear()
    return ok({"logged_out": True})


@bp.get("/me")
@login_required
def me():
    u = current_user()
    return ok({"username": u["username"], "role": u["role"], "email": u["email"], "csrf_token": generate_csrf()})
