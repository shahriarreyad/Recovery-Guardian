"""Offline, rule-based answers used when Gemini is unavailable.

Keyword intent detection + templates over the same read-only context.
"""


def _latest(backups, pred):
    return next((b for b in backups if pred(b)), None)


def _fmt_backup(b):
    return (f"Backup #{b['backup_id']} ({b['type']}, {b['started_at']}, {b['total_records']} records, "
            f"integrity {b['integrity_status']})")


def detect_intent(q):
    q = q.lower()
    rules = [
        ("import", ["import", "dataset", "upload"]),
        ("failed_backup", ["fail", "error", "why"]),
        ("latest", ["latest", "last successful", "most recent", "last backup"]),
        ("suspicious", ["suspicious", "deletion", "deleted", "anomal", "what happened", "unusual", "incident"]),
        ("affected", ["affected", "how many records", "how many rows", "lost"]),
        ("recommend", ["suitable", "safest", "safe", "recommend", "which backup", "restore", "recover"]),
        ("summary", ["summar", "activity", "overview", "status"]),
    ]
    for intent, words in rules:
        if any(w in q for w in words):
            return intent
    return "summary"


def answer(question, ctx, recommendation):
    intent = detect_intent(question)
    backups = ctx["recent_backups_newest_first"]
    alerts = ctx["recent_alerts"]
    changes = ctx["changes_last_72h"]
    ok = _latest(backups, lambda b: b["status"] == "SUCCESS")
    lines = []

    if intent == "latest":
        lines.append(f"The latest successful backup is {_fmt_backup(ok)}." if ok else
                     "There is no successful backup yet. Create one from Backup Management.")
    elif intent == "failed_backup":
        failed = _latest(backups, lambda b: b["status"] == "FAILED")
        if failed:
            lines.append(f"The most recent failed backup is #{failed['backup_id']} at {failed['started_at']}. "
                         f"Recorded error: {failed['error'] or 'no error message recorded'}.")
            streak = 0
            for b in backups:
                if b["status"] != "FAILED":
                    break
                streak += 1
            if streak > 1:
                lines.append(f"The last {streak} backups failed in a row.")
        else:
            lines.append("None of the recent backups failed.")
    elif intent == "suspicious":
        crit = [a for a in alerts if a["rule"] in ("MASS_DELETE", "MASS_UPDATE", "CHANGE_SPIKE")]
        if crit:
            a = crit[0]
            lines.append(f"Alert #{a['alert_id']} ({a['rule']}, {a['severity']}): {a['title']} - "
                         f"{a['observed']} rows, threshold {a['threshold']}, detected {a['detected_at']}.")
            incident_at = a["window_start"] or a["detected_at"]
            before = _latest(backups, lambda b: b["status"] == "SUCCESS" and b["started_at"] < incident_at)
            if before:
                lines.append(f"The last successful backup before it was {_fmt_backup(before)}.")
        else:
            lines.append("No mass deletion, mass update or change spike alert is recorded recently.")
    elif intent == "affected":
        deletes = sum(c["count"] for c in changes if c["op"] == "D")
        updates = sum(c["count"] for c in changes if c["op"] == "U")
        lines.append(f"In the last 72 hours {deletes} row deletions and {updates} row updates were logged.")
        by_table = [f"{c['table']}: {c['count']}" for c in changes if c["op"] == "D"]
        if by_table:
            lines.append("Deletions by table - " + ", ".join(by_table) + ".")
        lines.append("Open Recovery Preview for an exact row-by-row count against a chosen snapshot.")
    elif intent == "import":
        imps = ctx["recent_dataset_imports"]
        if imps:
            i = imps[0]
            lines.append(f"Last import #{i['import_id']} into {i['target_table']}: status {i['status']}, "
                         f"{i['inserted']} inserted, {i['skipped_duplicates']} duplicates skipped, "
                         f"{i['error_rows']} error rows (source: {i['source'] or i['file']}).")
            tot = ctx["imported_rows_by_table"]
            if tot:
                biggest = max(tot.items(), key=lambda kv: kv[1]["rows"])
                lines.append(f"Imported rows by table: " + ", ".join(f"{k} {v['rows']}" for k, v in tot.items())
                             + f". Most rows went into {biggest[0]}.")
        else:
            lines.append("No dataset has been imported yet.")
    elif intent == "recommend":
        pass  # covered by the recommendation block below
    else:
        counts = ctx["table_row_counts"]
        lines.append("Current rows: " + ", ".join(f"{k} {v}" for k, v in counts.items()) + ".")
        n_ok = sum(1 for b in backups if b["status"] == "SUCCESS")
        n_fail = sum(1 for b in backups if b["status"] == "FAILED")
        lines.append(f"Of the last {len(backups)} backups, {n_ok} succeeded and {n_fail} failed.")
        open_alerts = [a for a in alerts if a["status"] == "OPEN"]
        lines.append(f"There are {len(open_alerts)} open alert(s) among the recent ones.")

    if intent in ("recommend", "suspicious") or not lines:
        if recommendation.get("backup_id"):
            lines.append(f"Recommended recovery point: Backup #{recommendation['backup_id']} - "
                         f"{recommendation['reason']}. Open Recovery Preview to review the changes before confirming.")
        else:
            lines.append(f"No snapshot can be recommended: {recommendation.get('reason')}.")
    return " ".join(lines)
