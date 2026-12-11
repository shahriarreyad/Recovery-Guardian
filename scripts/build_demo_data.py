"""Build the static Demo Mode dataset: frontend/demo/demo-data.js

    python scripts/build_demo_data.py

No database is used. University rows come from data/seed_small.sql, the
STUDENT_PERFORMANCE rows from data/dataset/sample_student_performance.csv.
Backups, alerts, recoveries, audit entries and activity form one coherent,
clearly fictional week of history. Table metadata, dataset profiling, target
fit and the AI fallback answers are produced by the project's own code.
Event timestamps are written without fractions so the browser can move them
to "today" when the demo is opened (see frontend/demo/demo-mode.js).
"""
import hashlib
import json
import random
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ai import fallback  # noqa: E402
from src.database import table_registry as reg  # noqa: E402
from src.dataset import importer, mapper, preview  # noqa: E402
from src.notifications.mailer import EVENT_LABELS, EVENT_TYPES  # noqa: E402
from src.monitoring.anomaly import RULES  # noqa: E402

OUT = ROOT / "frontend" / "demo" / "demo-data.js"
rnd = random.Random(42)
ANCHOR = datetime.now().replace(second=0, microsecond=0)
DAY0 = datetime.combine(ANCHOR.date(), datetime.min.time())
USER = "shahriarreyad"


def at(days_ago, hh, mm=0):
    return DAY0 - timedelta(days=days_ago) + timedelta(hours=hh, minutes=mm)


def iso(dt):
    return dt.isoformat(timespec="seconds") if dt else None


def sha(*parts):
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()


# ---------------------------------------------------------------- seed rows
VALUE_RE = re.compile(r"\s*(NULL|DATE '([^']*)'|TIMESTAMP '([^']*)'|'((?:[^']|'')*)'|-?\d+(?:\.\d+)?)\s*(,|$)")


def parse_values(text):
    out, pos = [], 0
    while pos < len(text):
        m = VALUE_RE.match(text, pos)
        if not m:
            raise ValueError(f"cannot parse: {text[pos:pos + 40]}")
        tok = m.group(1)
        if tok == "NULL":
            out.append(None)
        elif m.group(2) is not None:
            out.append(date.fromisoformat(m.group(2)))
        elif m.group(3) is not None:
            out.append(datetime.fromisoformat(m.group(3)))
        elif m.group(4) is not None:
            out.append(m.group(4).replace("''", "'"))
        else:
            out.append(float(tok) if "." in tok else int(tok))
        pos = m.end()
    return out


def load_seed():
    tables = {t: [] for t in reg.TABLE_ORDER}
    ins = re.compile(r"^INSERT INTO (\w+) \(([^)]*)\) VALUES \((.*)\);$")
    for line in (ROOT / "data" / "seed_small.sql").read_text(encoding="utf-8").splitlines():
        m = ins.match(line.strip())
        if not m:
            continue
        cols = [c.strip().upper() for c in m.group(2).split(",")]
        tables[m.group(1).upper()].append(dict(zip(cols, parse_values(m.group(3)))))
    return tables


def finish_rows(table, rows, created):
    cols = reg.TABLES[table]["columns"]
    out = []
    for r in rows:
        row = {c: r.get(c) for c in cols}
        row["CREATED_AT"] = row["CREATED_AT"] or created
        out.append({k: reg.to_json_value(v) for k, v in row.items()})
    return out


seed = load_seed()
CREATED = at(30, 9)

# ------------------------------------------------------------ the story
# -7..0 days: daily scheduled snapshots at 02:00; -3d a dataset import (with a
# pre-import snapshot); -2d a mass deletion of ENROLLMENTS, detected and undone
# by recovery #1; -1d failed logins and a cancelled preview; today an OPEN
# mass update of PAYMENTS (newest incident).
T_IMPORT = at(3, 11, 6)
T_DELETE = at(2, 15, 40)
T_RECOVERY = at(2, 16, 6)
T_UPDATE = ANCHOR - timedelta(minutes=50)
DELETED_ENR = 42
UPDATED_PAY = 35

# Current (live) state: payments touched by today's mass update are REFUNDED.
pay_ids = sorted(rnd.sample([p["PAYMENT_ID"] for p in seed["PAYMENTS"]], UPDATED_PAY))
for p in seed["PAYMENTS"]:
    if p["PAYMENT_ID"] in pay_ids:
        p["_BEFORE_STATUS"] = p["STATUS"]
        p["STATUS"] = "REFUNDED"
        p["UPDATED_AT"] = T_UPDATE

# STUDENT_PERFORMANCE rows from the sample CSV (import #1)
perf_df = preview.read_dataframe(ROOT / "data" / "dataset" / "sample_student_performance.csv", "CSV")
perf, import_errors = [], []
PERF_MAP = {"AGE": "Age", "STUDY_HOURS_WEEKLY": "StudyTimeWeekly", "ABSENCES": "Absences",
            "ATTENDANCE_PCT": "Attendance", "GPA": "GPA"}
perf_cols = reg.TABLES["STUDENT_PERFORMANCE"]["columns"]
for row_no, r in enumerate(perf_df.to_dict("records"), start=2):
    vals, bad = {}, None
    for col, src in PERF_MAP.items():
        spec = perf_cols[col]
        try:
            v = int(r[src]) if spec["type"] == "int" else float(r[src])
            if (spec["min"] is not None and v < spec["min"]) or (spec["max"] is not None and v > spec["max"]):
                raise ValueError
            vals[col] = v
        except ValueError:
            bad = {"source_row_no": row_no, "column_name": src, "error_code": "INVALID_NUMBER",
                   "error_message": f"{col} must be a number between {spec['min']} and {spec['max']}.", "raw_value": r[src]}
            break
    if bad:
        import_errors.append(bad)
        continue
    perf.append({"PERF_ID": len(perf) + 1, "SOURCE_IMPORT_ID": 1, "EXTERNAL_REF": r["StudentID"], "STUDENT_ID": None,
                 **vals, "GENDER": r["Gender"], "GRADE_CLASS": r["GradeClass"],
                 "EXTRA_ATTRIBUTES": {"ParentalSupport": r["ParentalSupport"], "Extracurricular": r["Extracurricular"]},
                 "CREATED_AT": T_IMPORT})
seed["STUDENT_PERFORMANCE"] = perf
N_IMPORTED = len(perf)

records = {t: finish_rows(t, seed[t], CREATED) for t in reg.TABLE_ORDER}
live_counts = {t: len(records[t]) for t in reg.TABLE_ORDER}


def counts_at(ts):
    """Row counts of every table at a moment of the story."""
    c = dict(live_counts)
    if ts < T_IMPORT:
        c["STUDENT_PERFORMANCE"] = 0
    if T_DELETE <= ts < T_RECOVERY:
        c["ENROLLMENTS"] -= DELETED_ENR
    return c


# ---------------------------------------------------------------- backups
backups = []


def add_backup(ts, btype, label, status="SUCCESS", integrity="VERIFIED", error=None, by=None):
    if ts >= ANCHOR:
        return None
    job_id = len(backups) + 1
    counts = counts_at(ts)
    total = sum(counts.values())
    dur = int(25 + total * 0.03 + rnd.randint(0, 12))
    b = {"job_id": job_id, "backup_type": btype, "status": status, "label": label,
         "started_at": iso(ts), "finished_at": iso(ts + timedelta(milliseconds=dur)), "duration_ms": dur,
         "triggered_by": by if btype != "SCHEDULED" else None, "error_message": error,
         "schema_version": reg.SCHEMA_VERSION}
    if status == "SUCCESS":
        b.update({"file_name": f"backup_{job_id:05d}_{ts:%Y%m%d_%H%M%S}.jsonl.gz",
                  "file_size_bytes": int(total * 25.4 + rnd.randint(0, 400)), "sha256": sha("backup", job_id),
                  "total_records": total, "integrity_status": integrity,
                  "last_verified_at": iso(ts + timedelta(hours=1)) if integrity != "UNVERIFIED" else None,
                  "tables": [{"table_name": t, "row_count": counts[t], "table_checksum": sha(job_id, t)}
                             for t in reg.TABLE_ORDER]})
    else:
        b.update({"file_name": None, "file_size_bytes": None, "sha256": None, "total_records": None,
                  "integrity_status": None, "last_verified_at": None, "tables": []})
    backups.append(b)
    return b


plan = []
for d in range(7, -1, -1):
    plan.append((at(d, 2), "SCHEDULED", "Scheduled backup"))
plan += [(at(5, 14, 20), "MANUAL", "Before semester grade upload"),
         (at(3, 11, 5), "PRE_IMPORT", "Safety backup before import #1"),
         (at(2, 16, 5), "PRE_RESTORE", "Safety backup before recovery #1"),
         (at(2, 16, 30), "MANUAL", "After recovery #1 - verified state")]
plan.sort()
by_ts = {}
for ts, btype, label in plan:
    kw = {"by": USER}
    if ts == at(4, 2):
        kw.update(status="FAILED", error="Backup file write failed: [Errno 28] No space left on device (fault-injection test)")
    elif ts == at(6, 2):
        kw.update(integrity="CORRUPTED")
    elif ts == at(0, 2):
        kw.update(integrity="UNVERIFIED")
    b = add_backup(ts, btype, label, **kw)
    if b:
        by_ts[(ts, btype)] = b


def backup_before(ts):
    ok = [b for b in backups if b["status"] == "SUCCESS" and b["integrity_status"] not in ("CORRUPTED", "MISSING")
          and b["started_at"] < iso(ts)]
    return ok[-1] if ok else None


# ---------------------------------------------------------------- alerts
alerts = []


def add_alert(rule, sev, title, msg, table, metric, threshold, status, win, detected, job=None):
    if detected >= ANCHOR + timedelta(minutes=1):
        return
    alerts.append({"alert_id": len(alerts) + 1, "rule_code": rule, "severity": sev, "title": title, "message": msg,
                   "related_table": table, "related_job_id": job, "metric_value": metric, "threshold_value": threshold,
                   "status": status, "window_start": iso(win), "detected_at": iso(detected),
                   "email_sent": "N", "acknowledged_by": USER if status != "OPEN" else None})


failed_bk = next((b for b in backups if b["status"] == "FAILED"), None)
if failed_bk:
    add_alert("BACKUP_FAIL_STREAK", "CRITICAL", "Scheduled backup failed",
              f"Backup #{failed_bk['job_id']} failed: {failed_bk['error_message']}", None, 1, 2, "RESOLVED",
              at(4, 2), at(4, 2, 1), failed_bk["job_id"])
add_alert("MASS_DELETE", "CRITICAL", f"{DELETED_ENR} rows deleted from ENROLLMENTS in 5 minutes",
          f"{DELETED_ENR} deletes ({DELETED_ENR / 300:.0%} of the table) exceed the threshold of max(20 rows, 1%).",
          "ENROLLMENTS", DELETED_ENR, 20, "RESOLVED", T_DELETE, T_DELETE + timedelta(minutes=2))
add_alert("FAILED_LOGIN", "WARNING", "5 failed logins for user 'admin' in 10 minutes",
          "Repeated failed sign-in attempts from 10.0.0.23.", None, 5, 5, "ACKNOWLEDGED", at(1, 9, 2), at(1, 9, 12))
add_alert("CHANGE_SPIKE", "WARNING", "Unusual hourly change volume on STUDENTS",
          "38 changes in one hour versus a 7-day mean of 6.", "STUDENTS", 38, 21, "ACKNOWLEDGED", at(1, 13), at(1, 14, 1))
add_alert("MASS_UPDATE", "WARNING", f"{UPDATED_PAY} rows updated in PAYMENTS in 5 minutes",
          f"{UPDATED_PAY} payments changed to REFUNDED in one window ({UPDATED_PAY / 200:.0%} of the table).",
          "PAYMENTS", UPDATED_PAY, 20, "OPEN", T_UPDATE, T_UPDATE + timedelta(minutes=2))

# ---------------------------------------------------------------- recoveries
recoveries = []
src1 = backup_before(T_DELETE)
safety1 = by_ts.get((at(2, 16, 5), "PRE_RESTORE"))
if src1 and T_RECOVERY < ANCHOR:
    live_then = counts_at(T_RECOVERY - timedelta(minutes=1))
    snap = {t["table_name"]: t["row_count"] for t in src1["tables"]}
    steps = [("SAFETY_BACKUP", None, safety1 and safety1["total_records"], f"Safety backup #{safety1 and safety1['job_id']} created"),
             ("VERIFY_CHECKSUM", None, None, "Snapshot SHA-256 matches the stored checksum"),
             ("LOCK_TABLES", None, None, "Exclusive locks acquired on 7 tables")]
    steps += [("DELETE", t, live_then[t], "Live rows removed") for t in reversed(reg.TABLE_ORDER)]
    steps += [("INSERT", t, snap[t], "Snapshot rows inserted") for t in reg.TABLE_ORDER]
    steps += [("VERIFY_RESULT", None, None, "Table checksums match the snapshot; 0 orphan rows"), ("COMMIT", None, None, "Transaction committed")]
    dur = 1840
    recoveries.append({"recovery_id": 1, "source_job_id": src1["job_id"], "safety_backup_job_id": safety1 and safety1["job_id"],
                       "status": "SUCCESS", "verification_status": "PASSED", "rows_inserted": sum(snap.values()),
                       "rows_deleted": sum(live_then.values()), "duration_ms": dur, "requested_by": USER,
                       "created_at": iso(T_RECOVERY - timedelta(minutes=3)), "started_at": iso(T_RECOVERY),
                       "error_message": None,
                       "logs": [{"step_no": i, "step_name": s, "table_name": t, "status": "OK", "rows_affected": n, "message": m,
                                 "logged_at": iso(T_RECOVERY + timedelta(milliseconds=i * dur // len(steps)))}
                                for i, (s, t, n, m) in enumerate(steps, start=1)]})
src2 = backup_before(at(1, 10))
if src2 and at(1, 10) < ANCHOR:
    recoveries.append({"recovery_id": 2, "source_job_id": src2["job_id"], "safety_backup_job_id": None, "status": "CANCELLED",
                       "verification_status": None, "rows_inserted": None, "rows_deleted": None, "duration_ms": None,
                       "requested_by": USER, "created_at": iso(at(1, 10)), "started_at": iso(at(1, 10)),
                       "error_message": None, "logs": []})
recoveries.reverse()

# ---------------------------------------------------------------- change log
changes = []   # {at, table, op, n}
for d in range(30, -1, -1):
    for _ in range(rnd.randint(2, 5)):
        ts = at(d, rnd.randint(8, 18), rnd.randint(0, 59))
        if ts < ANCHOR:
            changes.append({"at": iso(ts), "table": rnd.choice(["STUDENTS", "ENROLLMENTS", "PAYMENTS", "TEACHERS"]),
                            "op": "U", "n": rnd.randint(1, 6)})
changes.append({"at": iso(at(1, 13, 20)), "table": "STUDENTS", "op": "U", "n": 38})
changes.append({"at": iso(T_IMPORT), "table": "STUDENT_PERFORMANCE", "op": "I", "n": N_IMPORTED})
changes.append({"at": iso(T_DELETE), "table": "ENROLLMENTS", "op": "D", "n": DELETED_ENR})
changes.append({"at": iso(T_UPDATE), "table": "PAYMENTS", "op": "U", "n": UPDATED_PAY})
changes = [c for c in changes if c["at"] < iso(ANCHOR)]
changes.sort(key=lambda c: c["at"])

# ---------------------------------------------------------------- datasets
files, file_previews = [], {}
for fid, (fname, source, status) in enumerate([
        ("sample_student_performance.csv", "Kaggle - Students Performance Dataset (sample)", "IMPORTED"),
        ("demo_upload.csv", "Demo upload", "UPLOADED")], start=1):
    path = ROOT / "data" / "dataset" / fname
    if not path.exists():
        continue
    df = preview.read_dataframe(path, "CSV")
    up = at(3, 10, 58) if fid == 1 else at(1, 11, 30)
    f = {"file_id": fid, "original_filename": fname, "source_name": source, "file_ext": "csv", "detected_type": "CSV",
         "file_size_bytes": path.stat().st_size, "row_count": len(df), "column_count": len(df.columns), "status": status,
         "uploaded_at": iso(up), "uploaded_by": USER, "successful_imports": 1 if status == "IMPORTED" else 0,
         "encoding": "utf-8", "delimiter": ",", "sheet_name": None, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    files.append(f)
    samples = {c: df[c].head(20).tolist() for c in df.columns}
    file_previews[fid] = {"file": {k: f[k] for k in ("file_id", "original_filename", "source_name", "file_size_bytes",
                                                    "detected_type", "encoding", "delimiter", "sheet_name", "sha256", "uploaded_at")},
                          "profile": preview.profile(df),
                          "target_fit": mapper.target_fit(list(df.columns), list(reg.TABLE_ORDER), samples)}
pre_imp = by_ts.get((at(3, 11, 5), "PRE_IMPORT"))
imports = [{"import_id": 1, "file_id": 1, "original_filename": "sample_student_performance.csv",
            "source_name": files[0]["source_name"] if files else "", "target_table": "STUDENT_PERFORMANCE",
            "import_mode": "VALID_ROWS_ONLY", "status": "PARTIAL" if import_errors else "SUCCESS", "total_rows": len(perf_df),
            "valid_rows": N_IMPORTED, "inserted_rows": N_IMPORTED, "error_rows": len(import_errors), "skipped_duplicates": 0, "pre_import_backup_id": pre_imp and pre_imp["job_id"],
            "started_at": iso(T_IMPORT), "finished_at": iso(T_IMPORT + timedelta(seconds=2)), "duration_ms": 1630,
            "imported_by": USER, "error_message": None}] if T_IMPORT < ANCHOR else []

# ---------------------------------------------------------------- audit log
audit = []


def log(ts, op, status="SUCCESS", table=None, tid=None, rows=None, ms=None, details=None, user=USER, ip="127.0.0.1"):
    if ts < ANCHOR:
        audit.append({"created_at": iso(ts), "username": user, "operation": op, "target_table": table,
                      "target_id": tid, "status": status, "affected_rows": rows, "duration_ms": ms,
                      "ip_address": ip, "details": details})


for d in range(7, -1, -1):
    log(at(d, 9, rnd.randint(0, 20)), "LOGIN_OK")
    log(at(d, 17, rnd.randint(30, 59)), "LOGOUT")
for b in backups:
    if b["backup_type"] in ("MANUAL", "SCHEDULED"):
        log(datetime.fromisoformat(b["started_at"]), "BACKUP_CREATE", "SUCCESS" if b["status"] == "SUCCESS" else "FAILED",
            "BACKUP_JOBS", b["job_id"], b["total_records"], b["duration_ms"], b["label"] if b["status"] == "SUCCESS" else b["error_message"],
            user=USER if b["backup_type"] == "MANUAL" else None)
for b in backups:
    if b["status"] == "SUCCESS" and b["integrity_status"] in ("VERIFIED", "CORRUPTED"):
        log(datetime.fromisoformat(b["started_at"]) + timedelta(hours=1), "BACKUP_VERIFY",
            "SUCCESS" if b["integrity_status"] == "VERIFIED" else "FAILED", "BACKUP_JOBS", b["job_id"],
            details=f"integrity {b['integrity_status']}", user=None)
for i in range(5):
    log(at(1, 9, 2 + 2 * i), "LOGIN_FAILED", "FAILED", details="invalid credentials", user="admin", ip="10.0.0.23")
log(at(1, 9, 30), "ALERT_ACK", table="SYSTEM_ALERTS", tid=3)
log(at(3, 10, 58), "DATASET_UPLOAD", table="DATASET_FILES", tid=1, rows=len(perf_df), details="sample_student_performance.csv")
log(at(3, 11, 2), "DATASET_MAPPING", table="DATASET_IMPORTS", tid=1, details="10 columns mapped to STUDENT_PERFORMANCE")
log(at(3, 11, 4), "DATASET_VALIDATE", table="DATASET_IMPORTS", tid=1, rows=len(perf_df), details=f"{N_IMPORTED} valid, {len(import_errors)} invalid")
log(T_IMPORT, "DATASET_IMPORT", table="STUDENT_PERFORMANCE", tid=1, rows=N_IMPORTED, ms=1630, details="mode VALID_ROWS_ONLY")
for k in range(6):
    sid = rnd.choice(records["STUDENTS"])["STUDENT_ID"]
    log(at(rnd.randint(0, 6), rnd.randint(10, 16), rnd.randint(0, 59)), "RECORD_UPDATE", table="STUDENTS", tid=sid, rows=1, ms=rnd.randint(8, 30))
log(at(2, 16, 3), "RECOVERY_PREVIEW", table="RECOVERY_JOBS", tid=1, details=f"backup #{src1['job_id'] if src1 else '-'}")
log(T_RECOVERY, "RECOVERY_EXECUTE", table="RECOVERY_JOBS", tid=1, rows=recoveries[-1]["rows_inserted"] if src1 else None, ms=1840)
log(at(1, 10), "RECOVERY_PREVIEW", table="RECOVERY_JOBS", tid=2)
log(at(1, 10, 4), "RECOVERY_CANCEL", table="RECOVERY_JOBS", tid=2)
log(at(0, 9, 40) if at(0, 9, 40) < ANCHOR else at(1, 15), "AI_QUERY", details="mode=fallback q=Which backup was the latest successful backup?")
audit.sort(key=lambda a: a["created_at"], reverse=True)
for i, a in enumerate(reversed(audit), start=1):
    a["audit_id"] = i

# ---------------------------------------------------------------- settings
settings = []
for m in re.finditer(r"INSERT INTO system_settings \(setting_key, setting_value, value_type, description\) VALUES "
                     r"\('([^']*)', '([^']*)', '([^']*)', '([^']*)'\);", (ROOT / "data" / "schema.sql").read_text(encoding="utf-8")):
    k, v, t, desc = m.groups()
    if k == "backup.interval_minutes":
        v = "1440"
    settings.append({"setting_key": k, "setting_value": v, "value_type": t, "description": desc})
thresholds = {s["setting_key"]: (float(s["setting_value"]) if s["value_type"] == "FLOAT" else int(s["setting_value"]))
              for s in settings}

# ---------------------------------------------------------------- AI assistant (project fallback code)
def ai_ctx():
    newest = sorted(backups, key=lambda b: b["job_id"], reverse=True)[:12]
    since = iso(ANCHOR - timedelta(hours=72))
    agg = {}
    for c in changes:
        if c["at"] >= since:
            agg[(c["table"], c["op"])] = agg.get((c["table"], c["op"]), 0) + c["n"]
    return {
        "table_row_counts": live_counts,
        "recent_backups_newest_first": [{"backup_id": b["job_id"], "type": b["backup_type"], "status": b["status"],
                                         "started_at": b["started_at"], "duration_ms": b["duration_ms"],
                                         "total_records": b["total_records"], "integrity_status": b["integrity_status"],
                                         "size_bytes": b["file_size_bytes"], "error": b["error_message"]} for b in newest],
        "recent_alerts": [{"alert_id": a["alert_id"], "rule": a["rule_code"], "severity": a["severity"], "title": a["title"],
                           "table": a["related_table"], "backup_id": a["related_job_id"], "observed": a["metric_value"],
                           "threshold": a["threshold_value"], "status": a["status"], "window_start": a["window_start"],
                           "detected_at": a["detected_at"]} for a in reversed(alerts)],
        "changes_last_72h": [{"table": t, "op": op, "count": n} for (t, op), n in sorted(agg.items())],
        "recent_dataset_imports": [{"import_id": i["import_id"], "target_table": i["target_table"], "status": i["status"],
                                    "total_rows": i["total_rows"], "inserted": i["inserted_rows"],
                                    "skipped_duplicates": i["skipped_duplicates"], "error_rows": i["error_rows"],
                                    "finished_at": i["finished_at"], "source": i["source_name"], "file": i["original_filename"]}
                                   for i in imports],
        "imported_rows_by_table": {"STUDENT_PERFORMANCE": {"rows": N_IMPORTED, "imports": 1}} if imports else {},
    }


open_incident = next((a for a in alerts if a["status"] == "OPEN" and a["rule_code"] in ("MASS_DELETE", "MASS_UPDATE", "CHANGE_SPIKE")), None)
rec_b = backup_before(datetime.fromisoformat(open_incident["window_start"])) if open_incident else backup_before(ANCHOR)
recommendation = ({"backup_id": rec_b["job_id"], "validated": True, "source": "backend_rules",
                   "reason": (f"latest usable snapshot taken before open incident #{open_incident['alert_id']} ({open_incident['rule_code']})"
                              if open_incident else "latest usable snapshot (no open critical incident)")}
                  if rec_b else {"backup_id": None, "validated": False, "source": "backend_rules", "reason": "no usable snapshot exists"})
ctx = ai_ctx()
intent_questions = {"import": "Summarize the last dataset import.", "failed_backup": "Why did the last backup fail?",
                    "latest": "Which backup was the latest successful backup?", "suspicious": "What happened before the suspicious deletion?",
                    "affected": "How many records could be affected?", "recommend": "Explain the safest recovery options.",
                    "summary": "Summarize the recent database activity."}
ai_answers = {intent: fallback.answer(q, ctx, recommendation) for intent, q in intent_questions.items()}

# ---------------------------------------------------------------- write
data = {
    "anchor": iso(ANCHOR),
    "user": {"username": USER, "role": "SUPER_ADMIN", "email": "demo@recovery-guardian.example"},
    "meta": reg.public_metadata(),
    "records": records,
    "backups": backups,
    "alerts": alerts,
    "rules": RULES,
    "thresholds": thresholds,
    "recoveries": recoveries,
    "changes": changes,
    "files": files,
    "file_previews": file_previews,
    "imports": imports,
    "import_errors": {"1": import_errors},
    "import_targets": importer.targets(),
    "audit": audit,
    "settings": settings,
    "notification_prefs": [{"event_type": e, "label": EVENT_LABELS[e], "email_enabled": True} for e in EVENT_TYPES],
    "ai": {"answers": ai_answers, "recommendation": recommendation},
    "pay_before": {str(p["PAYMENT_ID"]): p["_BEFORE_STATUS"] for p in seed["PAYMENTS"] if "_BEFORE_STATUS" in p},
}
OUT.parent.mkdir(parents=True, exist_ok=True)
body = json.dumps(data, separators=(",", ":"), ensure_ascii=False, default=str)
OUT.write_text("/* Generated by scripts/build_demo_data.py - fictional demo data, do not edit. */\n"
               f"window.RG_DEMO_DATA={body};\n", encoding="utf-8")
print(f"Wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1024:.0f} KB): "
      f"{sum(live_counts.values())} rows, {len(backups)} backups, {len(alerts)} alerts, {len(audit)} audit entries")
