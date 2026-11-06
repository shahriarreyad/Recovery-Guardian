"""SYSTEM_SETTINGS access with validation of known keys."""
from src.database.errors import AppError
from src.database.pool import query_all, query_one, execute

# key -> (type, min, max)
KNOWN = {
    "backup.interval_minutes": ("INT", 0, 10080),
    "backup.verify_interval_minutes": ("INT", 0, 10080),
    "anomaly.window_minutes": ("INT", 1, 120),
    "anomaly.mass_delete.min_rows": ("INT", 1, 1000000),
    "anomaly.mass_delete.pct": ("FLOAT", 0.1, 100),
    "anomaly.mass_update.min_rows": ("INT", 1, 1000000),
    "anomaly.mass_update.pct": ("FLOAT", 0.1, 100),
    "anomaly.failed_login.threshold": ("INT", 2, 100),
    "anomaly.failed_login.window_minutes": ("INT", 1, 1440),
    "anomaly.backup_fail.streak": ("INT", 1, 20),
    "anomaly.stale_backup.hours": ("INT", 1, 720),
    "anomaly.spike.sigma": ("FLOAT", 1, 10),
    "anomaly.spike.min_changes": ("INT", 1, 1000000),
    "auth.lockout_threshold": ("INT", 2, 50),
    "auth.lockout_minutes": ("INT", 1, 1440),
}

DEFAULTS = {
    "backup.interval_minutes": 0, "backup.verify_interval_minutes": 360,
    "anomaly.window_minutes": 5, "anomaly.mass_delete.min_rows": 50, "anomaly.mass_delete.pct": 5.0,
    "anomaly.mass_update.min_rows": 100, "anomaly.mass_update.pct": 10.0,
    "anomaly.failed_login.threshold": 5, "anomaly.failed_login.window_minutes": 10,
    "anomaly.backup_fail.streak": 2, "anomaly.stale_backup.hours": 24,
    "anomaly.spike.sigma": 3.0, "anomaly.spike.min_changes": 20,
    "auth.lockout_threshold": 5, "auth.lockout_minutes": 15,
}


def _convert(value_type, raw):
    if value_type == "INT":
        return int(float(raw))
    if value_type == "FLOAT":
        return float(raw)
    if value_type == "BOOL":
        return str(raw).lower() in ("1", "true", "yes", "y")
    return str(raw)


def get(key):
    try:
        row = query_one("SELECT setting_value, value_type FROM system_settings WHERE setting_key = :k", {"k": key})
    except AppError:
        row = None
    if not row:
        return DEFAULTS.get(key)
    try:
        return _convert(row["value_type"], row["setting_value"])
    except ValueError:
        return DEFAULTS.get(key)


def get_all_values():
    out = dict(DEFAULTS)
    for r in query_all("SELECT setting_key, setting_value, value_type FROM system_settings"):
        try:
            out[r["setting_key"]] = _convert(r["value_type"], r["setting_value"])
        except ValueError:
            pass
    return out


def list_settings():
    return query_all("""SELECT s.setting_key, s.setting_value, s.value_type, s.description, s.updated_at,
                               a.username AS updated_by
                          FROM system_settings s LEFT JOIN admin_users a ON a.admin_id = s.updated_by
                         ORDER BY s.setting_key""")


def update_settings(values, admin_id):
    errors, clean = {}, {}
    for key, raw in (values or {}).items():
        if key not in KNOWN:
            errors[key] = "unknown setting"
            continue
        vtype, lo, hi = KNOWN[key]
        try:
            v = _convert(vtype, raw)
        except (TypeError, ValueError):
            errors[key] = f"must be {vtype.lower()}"
            continue
        if not (lo <= v <= hi):
            errors[key] = f"must be between {lo} and {hi}"
            continue
        clean[key] = (v, vtype)
    if errors:
        raise AppError("VALIDATION_ERROR", "Some settings are invalid.", 422, fields=errors)
    for key, (v, vtype) in clean.items():
        execute("""MERGE INTO system_settings s
                   USING (SELECT :k AS setting_key FROM dual) x ON (s.setting_key = x.setting_key)
                   WHEN MATCHED THEN UPDATE SET setting_value = :v, updated_by = :a, updated_at = SYSTIMESTAMP
                   WHEN NOT MATCHED THEN INSERT (setting_key, setting_value, value_type, updated_by)
                        VALUES (:k, :v, :t, :a)""",
                {"k": key, "v": str(v), "t": vtype, "a": admin_id})
    return list(clean.keys())
