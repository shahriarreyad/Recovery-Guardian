"""Backend-side validation of AI recommendations + deterministic recommender.

The AI may only *suggest* a backup id. The backend decides whether that
suggestion is acceptable. A suggestion is accepted only if the backup exists,
succeeded, is not corrupted/missing, and was taken before the earliest open
critical incident (if there is one).
"""
from src.database.pool import query_one

UNUSABLE = ("CORRUPTED", "MISSING", "VERIFY_FAILED")


def _earliest_open_incident():
    return query_one("""SELECT alert_id, rule_code, title, NVL(window_start, detected_at) AS at
                          FROM system_alerts
                         WHERE status <> 'RESOLVED' AND severity = 'CRITICAL'
                           AND rule_code IN ('MASS_DELETE', 'MASS_UPDATE', 'CHANGE_SPIKE')
                         ORDER BY NVL(window_start, detected_at) FETCH FIRST 1 ROWS ONLY""")


def recommend():
    """Deterministic, rule-based recommendation used for validation and fallback."""
    incident = _earliest_open_incident()
    if incident:
        b = query_one("""SELECT j.job_id, j.started_at, m.integrity_status, m.total_records
                           FROM backup_jobs j JOIN backup_metadata m ON m.job_id = j.job_id
                          WHERE j.status = 'SUCCESS' AND m.integrity_status NOT IN ('CORRUPTED','MISSING','VERIFY_FAILED')
                            AND j.started_at < :t
                          ORDER BY j.started_at DESC FETCH FIRST 1 ROWS ONLY""", {"t": incident["at"]})
        reason = (f"latest usable snapshot taken before open incident #{incident['alert_id']} "
                  f"({incident['rule_code']})") if b else "no usable snapshot exists before the open incident"
    else:
        b = query_one("""SELECT j.job_id, j.started_at, m.integrity_status, m.total_records
                           FROM backup_jobs j JOIN backup_metadata m ON m.job_id = j.job_id
                          WHERE j.status = 'SUCCESS' AND m.integrity_status NOT IN ('CORRUPTED','MISSING','VERIFY_FAILED')
                          ORDER BY j.started_at DESC FETCH FIRST 1 ROWS ONLY""")
        reason = "latest usable snapshot (no open critical incident)" if b else "no usable snapshot exists"
    if not b:
        return {"backup_id": None, "reason": reason, "incident": incident}
    return {"backup_id": int(b["job_id"]), "started_at": b["started_at"], "integrity_status": b["integrity_status"],
            "total_records": b["total_records"], "reason": reason, "incident": incident,
            "needs_verification": b["integrity_status"] != "VERIFIED"}


def validate(ai_backup_id):
    """Returns the recommendation block that is shown to the admin."""
    backend = recommend()
    if ai_backup_id is None:
        return {"backup_id": backend["backup_id"], "validated": backend["backup_id"] is not None,
                "source": "backend_rules", "reason": backend["reason"]}
    row = query_one("""SELECT j.job_id, j.status, j.started_at, m.integrity_status
                         FROM backup_jobs j LEFT JOIN backup_metadata m ON m.job_id = j.job_id
                        WHERE j.job_id = :j""", {"j": int(ai_backup_id)})
    problem = None
    if not row:
        problem = f"backup #{ai_backup_id} does not exist"
    elif row["status"] != "SUCCESS":
        problem = f"backup #{ai_backup_id} has status {row['status']}"
    elif row["integrity_status"] in UNUSABLE:
        problem = f"backup #{ai_backup_id} is {row['integrity_status']}"
    elif backend["incident"] and row["started_at"] >= backend["incident"]["at"]:
        problem = f"backup #{ai_backup_id} was taken after the open incident #{backend['incident']['alert_id']}"
    if problem:
        return {"backup_id": backend["backup_id"], "validated": backend["backup_id"] is not None,
                "source": "backend_rules", "overridden_ai_suggestion": int(ai_backup_id),
                "reason": f"AI suggestion overridden: {problem}. Backend recommends: {backend['reason']}."}
    note = "" if backend["backup_id"] == int(ai_backup_id) else \
        f" (backend rules would choose #{backend['backup_id']}: {backend['reason']})"
    return {"backup_id": int(ai_backup_id), "validated": True, "source": "ai_validated",
            "reason": "AI suggestion passed backend checks: exists, SUCCESS, not corrupted, before any open incident"
                      + note}
