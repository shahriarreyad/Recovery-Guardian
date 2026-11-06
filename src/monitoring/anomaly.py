"""Rule-based anomaly detection.

Rule functions are PURE (plain numbers in, findings out). The same functions
are used by:
  * run_detection()           - live data from Oracle (DATA_CHANGE_LOG, AUDIT_LOGS, BACKUP_JOBS)
  * scripts/run_experiments.py - labelled synthetic windows for precision/recall
Sessions whose CLIENT_IDENTIFIER starts with IMPORT: or ARG_RESTORE are
intentional bulk operations and are excluded from the mass-change rules.
"""
import logging
import math
from datetime import datetime

from src.database.pool import query_all, query_value
from src.monitoring import settings as cfg
from src.monitoring.alerts import create_alert

log = logging.getLogger(__name__)

RULES = [
    {"code": "MASS_DELETE", "severity": "CRITICAL",
     "description": "Deletes on one table within the window exceed max(min_rows, pct% of table size)."},
    {"code": "MASS_UPDATE", "severity": "WARNING",
     "description": "Updates on one table within the window exceed max(min_rows, pct% of table size)."},
    {"code": "FAILED_LOGIN", "severity": "WARNING",
     "description": "Failed logins for one username within the login window reach the threshold."},
    {"code": "BACKUP_FAIL_STREAK", "severity": "CRITICAL",
     "description": "The most recent N backups all failed."},
    {"code": "STALE_BACKUP", "severity": "WARNING",
     "description": "No successful backup within the configured number of hours."},
    {"code": "CHANGE_SPIKE", "severity": "WARNING",
     "description": "Changes in the last hour exceed mean + sigma x std of the previous 7 days' hourly counts."},
]


# ---------------------------------------------------------------------------
# Pure rule functions
# ---------------------------------------------------------------------------
def threshold_for(table_size, min_rows, pct):
    return max(int(min_rows), int(math.ceil((table_size or 0) * float(pct) / 100.0)))


def rule_mass_change(counts, table_sizes, min_rows, pct):
    """counts: {table: n_changes_in_window}. Returns [(table, n, threshold)].

    table_sizes should be the size BEFORE the change. For deletes the live
    table is smaller after the delete, so the caller adds the deleted count back.
    """
    findings = []
    for table, n in counts.items():
        thr = threshold_for(table_sizes.get(table, 0), min_rows, pct)
        if n >= thr:
            findings.append((table, int(n), thr))
    return findings


def rule_failed_logins(failed_by_user, threshold):
    return [(u, int(n)) for u, n in failed_by_user.items() if n >= threshold]


def rule_backup_streak(recent_statuses, streak):
    """recent_statuses: newest first, e.g. ['FAILED', 'FAILED', 'SUCCESS']."""
    if len(recent_statuses) < streak:
        return False
    return all(s == "FAILED" for s in recent_statuses[:streak])


def rule_change_spike(current_count, history_counts, sigma, min_changes, min_history=24):
    """Returns (is_spike, threshold) using mean + sigma*std of hourly history."""
    if len(history_counts) < min_history or current_count < min_changes:
        return False, None
    mean = sum(history_counts) / len(history_counts)
    var = sum((x - mean) ** 2 for x in history_counts) / len(history_counts)
    thr = mean + sigma * math.sqrt(var)
    thr = max(thr, float(min_changes))
    return current_count > thr, round(thr, 2)


# ---------------------------------------------------------------------------
# Live detection against Oracle
# ---------------------------------------------------------------------------
_EXCLUDE = "(client_identifier IS NULL OR (client_identifier NOT LIKE 'IMPORT:%' AND client_identifier NOT LIKE 'ARG_RESTORE%'))"


def _window_counts(minutes):
    rows = query_all(
        f"""SELECT table_name, operation, COUNT(*) AS n, MIN(changed_at) AS first_at, MAX(changed_at) AS last_at
              FROM data_change_log
             WHERE changed_at >= SYSTIMESTAMP - NUMTODSINTERVAL(:m, 'MINUTE') AND {_EXCLUDE}
             GROUP BY table_name, operation""", {"m": minutes})
    out = {"D": {}, "U": {}, "I": {}}
    times = {}
    for r in rows:
        out[r["operation"]][r["table_name"]] = int(r["n"])
        times[(r["operation"], r["table_name"])] = (r["first_at"], r["last_at"])
    return out, times


def burst_start(timestamps):
    """Start of the busiest one-second burst.

    A mass delete/update is usually one statement, so its rows share (almost) the
    same timestamp. Using the first change of the whole window would wrongly move
    the incident earlier when ordinary single-row changes happened shortly before.
    """
    if not timestamps:
        return None
    buckets = {}
    for t in timestamps:
        buckets.setdefault(t.replace(microsecond=0), []).append(t)
    busiest = max(buckets.values(), key=len)
    return min(busiest)


def _burst_window(table, op, minutes):
    rows = query_all(
        f"""SELECT changed_at FROM data_change_log
             WHERE table_name = :t AND operation = :o AND {_EXCLUDE}
               AND changed_at >= SYSTIMESTAMP - NUMTODSINTERVAL(:m, 'MINUTE')""",
        {"t": table, "o": op, "m": minutes})
    ts = [r["changed_at"] for r in rows]
    return burst_start(ts), (max(ts) if ts else None)


def run_detection():
    """Run every rule once. Returns a list of created alert ids/descriptions."""
    from src.database.repository import table_counts
    s = cfg.get_all_values()
    created = []
    window = s["anomaly.window_minutes"]

    counts, times = _window_counts(window)
    sizes_now = table_counts()

    # MASS_DELETE (size before delete = current size + deleted rows)
    sizes_before_delete = {t: sizes_now.get(t, 0) + counts["D"].get(t, 0) for t in sizes_now}
    for table, n, thr in rule_mass_change(counts["D"], sizes_before_delete,
                                          s["anomaly.mass_delete.min_rows"], s["anomaly.mass_delete.pct"]):
        ws, we = _burst_window(table, "D", window)
        aid = create_alert("MASS_DELETE", "CRITICAL", f"Mass deletion detected on {table}",
                           f"{n} rows were deleted from {table} within {window} minutes.",
                           related_table=table, metric_value=n, threshold_value=thr,
                           window_start=ws, window_end=we, dedup_minutes=max(window * 2, 15))
        if aid:
            created.append({"alert_id": aid, "rule": "MASS_DELETE", "table": table})

    # MASS_UPDATE
    for table, n, thr in rule_mass_change(counts["U"], sizes_now,
                                          s["anomaly.mass_update.min_rows"], s["anomaly.mass_update.pct"]):
        ws, we = _burst_window(table, "U", window)
        aid = create_alert("MASS_UPDATE", "WARNING", f"Unusual mass update on {table}",
                           f"{n} rows were updated in {table} within {window} minutes.",
                           related_table=table, metric_value=n, threshold_value=thr,
                           window_start=ws, window_end=we, dedup_minutes=max(window * 2, 15))
        if aid:
            created.append({"alert_id": aid, "rule": "MASS_UPDATE", "table": table})

    # FAILED_LOGIN
    rows = query_all("""SELECT target_id AS username, COUNT(*) AS n FROM audit_logs
                         WHERE operation = 'LOGIN_FAILED'
                           AND created_at >= SYSTIMESTAMP - NUMTODSINTERVAL(:m, 'MINUTE')
                         GROUP BY target_id""", {"m": s["anomaly.failed_login.window_minutes"]})
    failed = {r["username"] or "(unknown)": int(r["n"]) for r in rows}
    for user, n in rule_failed_logins(failed, s["anomaly.failed_login.threshold"]):
        aid = create_alert("FAILED_LOGIN", "WARNING", f"Repeated failed logins for '{user[:40]}'",
                           f"{n} failed login attempts within {s['anomaly.failed_login.window_minutes']} minutes.",
                           related_table="ADMIN_USERS", metric_value=n,
                           threshold_value=s["anomaly.failed_login.threshold"],
                           dedup_minutes=s["anomaly.failed_login.window_minutes"])
        if aid:
            created.append({"alert_id": aid, "rule": "FAILED_LOGIN"})

    created += check_backup_rules(s)

    # CHANGE_SPIKE (all tables together, hourly buckets)
    hist = query_all(
        f"""SELECT TRUNC(changed_at, 'HH24') AS h, COUNT(*) AS n FROM data_change_log
             WHERE changed_at >= SYSTIMESTAMP - INTERVAL '7' DAY
               AND changed_at < SYSTIMESTAMP - INTERVAL '1' HOUR AND {_EXCLUDE}
             GROUP BY TRUNC(changed_at, 'HH24')""")
    hours_with_data = {r["h"]: int(r["n"]) for r in hist}
    first = query_value(f"SELECT MIN(changed_at) FROM data_change_log WHERE {_EXCLUDE}")
    if first:
        span_hours = int((datetime.now() - first).total_seconds() // 3600) - 1
        span_hours = max(0, min(span_hours, 7 * 24 - 1))
        history = list(hours_with_data.values()) + [0] * max(0, span_hours - len(hours_with_data))
        current = query_value(
            f"""SELECT COUNT(*) FROM data_change_log
                 WHERE changed_at >= SYSTIMESTAMP - INTERVAL '1' HOUR AND {_EXCLUDE}""") or 0
        spike, thr = rule_change_spike(int(current), history, s["anomaly.spike.sigma"], s["anomaly.spike.min_changes"])
        if spike:
            aid = create_alert("CHANGE_SPIKE", "WARNING", "Unusual data modification frequency",
                               f"{current} changes in the last hour (threshold {thr}).",
                               metric_value=int(current), threshold_value=thr, dedup_minutes=60)
            if aid:
                created.append({"alert_id": aid, "rule": "CHANGE_SPIKE"})
    return created


def check_backup_rules(s=None):
    s = s or cfg.get_all_values()
    created = []
    streak = s["anomaly.backup_fail.streak"]
    rows = query_all("""SELECT job_id, status FROM backup_jobs WHERE status <> 'RUNNING'
                         ORDER BY job_id DESC FETCH FIRST :n ROWS ONLY""", {"n": streak})
    if rule_backup_streak([r["status"] for r in rows], streak):
        aid = create_alert("BACKUP_FAIL_STREAK", "CRITICAL", f"{streak} consecutive backups failed",
                           "The most recent backups all failed. Recovery points are not being created.",
                           related_job_id=rows[0]["job_id"], metric_value=streak, threshold_value=streak,
                           dedup_minutes=24 * 60)
        if aid:
            created.append({"alert_id": aid, "rule": "BACKUP_FAIL_STREAK"})

    hours = s["anomaly.stale_backup.hours"]
    any_backup = query_value("SELECT COUNT(*) FROM backup_jobs")
    recent_ok = query_value("""SELECT COUNT(*) FROM backup_jobs WHERE status = 'SUCCESS'
                                AND started_at >= SYSTIMESTAMP - NUMTODSINTERVAL(:h, 'HOUR')""", {"h": hours})
    if any_backup and not recent_ok:
        aid = create_alert("STALE_BACKUP", "WARNING", f"No successful backup in the last {hours} hours",
                           "Create a backup so that a recent recovery point exists.",
                           metric_value=0, threshold_value=hours, dedup_minutes=hours * 60)
        if aid:
            created.append({"alert_id": aid, "rule": "STALE_BACKUP"})
    return created


def stats():
    by_rule = query_all("""SELECT rule_code, severity, COUNT(*) AS total,
                                  SUM(CASE WHEN status = 'OPEN' THEN 1 ELSE 0 END) AS open_count
                             FROM system_alerts GROUP BY rule_code, severity ORDER BY rule_code""")
    recent = query_all("""SELECT table_name, operation, COUNT(*) AS n FROM data_change_log
                           WHERE changed_at >= SYSTIMESTAMP - INTERVAL '24' HOUR
                           GROUP BY table_name, operation ORDER BY table_name, operation""")
    return {"by_rule": by_rule, "changes_24h": recent}
