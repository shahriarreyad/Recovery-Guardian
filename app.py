"""Oracle AI Recovery Guardian - Flask entry point.

    python app.py            -> http://127.0.0.1:5000
"""
import logging
import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from logging.handlers import RotatingFileHandler

import oracledb
from flask import Flask, jsonify, request, send_from_directory
from flask.json.provider import DefaultJSONProvider
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.exceptions import HTTPException

from config import BASE_DIR, Config
from src.api import register_blueprints
from src.database.errors import AppError, map_oracle_error

FRONTEND = BASE_DIR / "frontend"


class JSONProvider(DefaultJSONProvider):
    """ISO-8601 dates instead of Flask's default HTTP-date format."""

    @staticmethod
    def default(o):
        if isinstance(o, datetime):
            return o.isoformat(timespec="seconds")
        if isinstance(o, date):
            return o.isoformat()
        if isinstance(o, Decimal):
            return float(o)
        return DefaultJSONProvider.default(o)


def setup_logging():
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fh = RotatingFileHandler(Config.LOG_DIR / "app.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.handlers = [fh, sh]
    logging.getLogger("apscheduler").setLevel(logging.WARNING)


def create_app(start_scheduler=True):
    app = Flask(__name__, static_folder=None)
    app.json = JSONProvider(app)
    app.config.update(
        SECRET_KEY=Config.SECRET_KEY,
        MAX_CONTENT_LENGTH=(Config.MAX_UPLOAD_MB + 1) * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true",
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=Config.SESSION_MINUTES),
        SESSION_REFRESH_EACH_REQUEST=True,
        WTF_CSRF_TIME_LIMIT=None,  # token lives as long as the session
        WTF_CSRF_HEADERS=["X-CSRF-Token"],
    )
    CSRFProtect(app)
    register_blueprints(app)

    # ---------------- errors: always JSON for /api ----------------
    @app.errorhandler(AppError)
    def app_error(err):
        return jsonify(err.to_dict()), err.status

    @app.errorhandler(oracledb.Error)
    def ora_error(exc):
        err = map_oracle_error(exc)
        return jsonify(err.to_dict()), err.status

    @app.errorhandler(CSRFError)
    def csrf_error(exc):
        return jsonify(AppError("CSRF_FAILED", "Security token missing or expired. Reload the page.", 400).to_dict()), 400

    @app.errorhandler(413)
    def too_large(exc):
        return jsonify(AppError("FILE_TOO_LARGE", f"Uploads are limited to {Config.MAX_UPLOAD_MB} MB.", 413).to_dict()), 413

    @app.errorhandler(HTTPException)
    def http_error(exc):
        if request.path.startswith("/api/"):
            return jsonify(AppError("HTTP_" + str(exc.code), exc.description or exc.name, exc.code).to_dict()), exc.code
        return exc

    @app.errorhandler(Exception)
    def unexpected(exc):
        logging.getLogger("app").exception("Unhandled error on %s", request.path)
        return jsonify(AppError("INTERNAL_ERROR", "An unexpected error occurred.", 500).to_dict()), 500

    # ---------------- security headers ----------------
    @app.after_request
    def headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Content-Security-Policy",
                                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                "script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---------------- frontend (static files only from /frontend) ----------------
    @app.get("/")
    def index():
        return send_from_directory(FRONTEND, "index.html")

    @app.get("/<path:filename>")
    def frontend(filename):
        if filename.startswith("api/"):
            raise AppError("HTTP_404", "Not found.", 404)
        return send_from_directory(FRONTEND, filename)

    if start_scheduler and Config.SCHEDULER_ENABLED:
        import threading
        from src.backup import scheduler
        from src.backup.service import mark_stale_running

        def _startup_tasks():
            # Runs in the background so the web server starts at once even if Oracle is down.
            mark_stale_running()
            scheduler.start()

        threading.Thread(target=_startup_tasks, name="startup", daemon=True).start()
    return app


if __name__ == "__main__":
    setup_logging()
    log = logging.getLogger("app")
    if Config.SECRET_KEY_GENERATED:
        log.warning("SECRET_KEY is not set in .env - a temporary key is used; sessions end on restart.")
    application = create_app()
    log.info("Oracle AI Recovery Guardian on http://%s:%s", Config.HOST, Config.PORT)
    # use_reloader=False so the scheduler is never started twice
    application.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG, use_reloader=False)
