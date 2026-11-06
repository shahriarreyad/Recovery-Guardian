"""Admin authentication: scrypt password hashes, lockout, session helpers."""
from functools import wraps

from flask import session
from werkzeug.security import check_password_hash, generate_password_hash

from src.database.errors import AppError
from src.database.pool import execute, query_one
from src.monitoring import settings as cfg
from src.monitoring.audit import log_audit

ROLE_LEVEL = {"VIEWER": 1, "DBA": 2, "SUPER_ADMIN": 3}
# A real hash used to keep timing similar when the username does not exist
_DUMMY_HASH = generate_password_hash("not-a-real-password")


def hash_password(password):
    if not password or len(password) < 8:
        raise AppError("WEAK_PASSWORD", "Password must be at least 8 characters.", 422)
    return generate_password_hash(password)  # scrypt with random salt (Werkzeug 3)


def authenticate(username, password):
    username = (username or "").strip()[:40]
    if not username or not password:
        raise AppError("VALIDATION_ERROR", "Username and password are required.", 422)

    row = query_one("""SELECT admin_id, username, email, password_hash, role, is_active, failed_attempts,
                              CASE WHEN locked_until > SYSTIMESTAMP THEN 1 ELSE 0 END AS is_locked,
                              locked_until
                         FROM admin_users WHERE username = :u""", {"u": username})
    if not row:
        check_password_hash(_DUMMY_HASH, password)
        log_audit(None, "LOGIN_FAILED", "FAILED", target_table="ADMIN_USERS", target_id=username,
                  username=username, details="unknown user")
        raise AppError("INVALID_CREDENTIALS", "Invalid username or password.", 401)

    if row["is_locked"]:
        log_audit(None, "LOGIN_FAILED", "DENIED", target_table="ADMIN_USERS", target_id=username,
                  username=username, details="account locked")
        raise AppError("ACCOUNT_LOCKED", "Account is temporarily locked after repeated failed logins.", 423,
                       extra={"locked_until": row["locked_until"].isoformat() if row["locked_until"] else None})

    if row["is_active"] != "Y" or not check_password_hash(row["password_hash"], password):
        threshold = cfg.get("auth.lockout_threshold")
        minutes = cfg.get("auth.lockout_minutes")
        execute("""UPDATE admin_users
                      SET failed_attempts = CASE WHEN locked_until <= SYSTIMESTAMP THEN 1
                                                 ELSE failed_attempts + 1 END,
                          locked_until = CASE WHEN (CASE WHEN locked_until <= SYSTIMESTAMP THEN 1
                                                         ELSE failed_attempts + 1 END) >= :t
                                              THEN SYSTIMESTAMP + NUMTODSINTERVAL(:m, 'MINUTE') END
                    WHERE admin_id = :id""", {"t": threshold, "m": minutes, "id": row["admin_id"]})
        log_audit(None, "LOGIN_FAILED", "FAILED", target_table="ADMIN_USERS", target_id=username,
                  username=username, details="bad password" if row["is_active"] == "Y" else "inactive")
        raise AppError("INVALID_CREDENTIALS", "Invalid username or password.", 401)

    execute("""UPDATE admin_users SET failed_attempts = 0, locked_until = NULL, last_login_at = SYSTIMESTAMP
                WHERE admin_id = :id""", {"id": row["admin_id"]})
    user = {"admin_id": row["admin_id"], "username": row["username"], "email": row["email"], "role": row["role"]}
    log_audit(user, "LOGIN_OK", "SUCCESS", target_table="ADMIN_USERS", target_id=row["username"])
    return user


def verify_password(admin_id, password):
    row = query_one("SELECT password_hash FROM admin_users WHERE admin_id = :id AND is_active = 'Y'",
                    {"id": admin_id})
    return bool(row and password and check_password_hash(row["password_hash"], password))


def start_session(user):
    session.clear()  # prevents session fixation
    session.permanent = True
    session["user"] = user


def current_user():
    return session.get("user")


def login_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not current_user():
            raise AppError("UNAUTHENTICATED", "Please log in.", 401)
        return func(*args, **kwargs)
    return wrapper


def role_required(min_role):
    def deco(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                raise AppError("UNAUTHENTICATED", "Please log in.", 401)
            if ROLE_LEVEL.get(user.get("role"), 0) < ROLE_LEVEL[min_role]:
                log_audit(user, "ACCESS_DENIED", "DENIED", details=func.__name__)
                raise AppError("FORBIDDEN", f"This action requires the {min_role} role.", 403)
            return func(*args, **kwargs)
        return wrapper
    return deco
