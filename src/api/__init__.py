"""REST API blueprints."""
from flask import jsonify, request

from src.database.errors import AppError


def ok(data=None, status=200):
    return jsonify({"success": True, "data": data}), status


def body():
    data = request.get_json(silent=True)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise AppError("VALIDATION_ERROR", "Request body must be a JSON object.", 422)
    return data


def arg_int(name, default, lo=None, hi=None):
    raw = request.args.get(name)
    if raw in (None, ""):
        return default
    try:
        v = int(raw)
    except ValueError:
        raise AppError("VALIDATION_ERROR", f"{name} must be an integer.", 422)
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def register_blueprints(app):
    from src.api import (ai, alerts, audit, auth, backups, dashboard, datasets, demo, records, recovery,
                         settings)
    for mod in (auth, dashboard, records, backups, recovery, ai, alerts, audit, settings, datasets, demo):
        app.register_blueprint(mod.bp)
