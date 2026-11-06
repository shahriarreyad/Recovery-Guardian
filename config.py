"""Central configuration. All secrets come from environment variables (.env)."""
import os
import re
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _int(name, default):
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _path(name, default):
    p = Path(os.getenv(name, default))
    if not p.is_absolute():
        p = BASE_DIR / p
    p.mkdir(parents=True, exist_ok=True)
    return p


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY") or ""
    DEBUG = _bool("FLASK_DEBUG")
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = _int("PORT", 5000)
    SESSION_MINUTES = _int("SESSION_MINUTES", 30)

    ORACLE_USER = os.getenv("ORACLE_USER", "")
    ORACLE_PASSWORD = os.getenv("ORACLE_PASSWORD", "")
    ORACLE_DSN = os.getenv("ORACLE_DSN", "localhost:1521/FREEPDB1")
    ORACLE_SCHEMA = (os.getenv("ORACLE_SCHEMA") or "").strip().upper()

    BACKUP_DIR = _path("BACKUP_DIR", "data/backups")
    UPLOAD_DIR = _path("UPLOAD_DIR", "data/imported")
    LOG_DIR = _path("LOG_DIR", "logs")
    MAX_UPLOAD_MB = _int("MAX_UPLOAD_MB", 20)
    MAX_IMPORT_ROWS = _int("MAX_IMPORT_ROWS", 200000)

    SCHEDULER_ENABLED = _bool("SCHEDULER_ENABLED", True)

    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    AI_TIMEOUT_SECONDS = _int("AI_TIMEOUT_SECONDS", 15)

    MAIL_PROVIDER = os.getenv("MAIL_PROVIDER", "none").strip().lower()
    MAIL_FROM = os.getenv("MAIL_FROM", "Recovery Guardian <no-reply@example.com>")
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = _int("SMTP_PORT", 587)
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")

    DEMO_MODE = _bool("DEMO_MODE", False)
    FAULT_INJECTION = os.getenv("FAULT_INJECTION", "").strip().lower()


if Config.ORACLE_SCHEMA and not re.fullmatch(r"[A-Z][A-Z0-9_$#]{0,127}", Config.ORACLE_SCHEMA):
    raise ValueError("ORACLE_SCHEMA must be a plain Oracle identifier")

if not Config.SECRET_KEY:
    # Sessions will not survive a restart, but the app stays secure.
    Config.SECRET_KEY = secrets.token_hex(32)
    Config.SECRET_KEY_GENERATED = True
else:
    Config.SECRET_KEY_GENERATED = False
