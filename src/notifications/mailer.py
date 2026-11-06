"""Email notifications via SMTP or the Resend HTTP API.

Emails are sent in a background thread so API requests never wait on SMTP.
Every attempt is recorded in NOTIFICATION_LOG (SENT / FAILED / SKIPPED).
"""
import logging
import smtplib
import threading
from email.message import EmailMessage
from email.utils import parseaddr

from config import Config
from src.database.errors import AppError
from src.database.pool import execute, query_all

log = logging.getLogger(__name__)

EVENT_TYPES = ["BACKUP_FAILED", "MASS_DELETE", "BACKUP_CORRUPTED", "RECOVERY_DONE", "CRITICAL_ALERT"]
EVENT_LABELS = {
    "BACKUP_FAILED": "Backup failure",
    "MASS_DELETE": "Suspicious mass deletion",
    "BACKUP_CORRUPTED": "Backup corruption detected",
    "RECOVERY_DONE": "Recovery completed",
    "CRITICAL_ALERT": "Other critical alerts",
}


def _send_smtp(to, subject, body):
    msg = EmailMessage()
    msg["From"] = Config.MAIL_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT, timeout=20) as s:
        s.ehlo()
        s.starttls()
        s.ehlo()
        if Config.SMTP_USER:
            s.login(Config.SMTP_USER, Config.SMTP_PASSWORD)
        s.send_message(msg)


def _send_resend(to, subject, body):
    import requests
    r = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {Config.RESEND_API_KEY}"},
        json={"from": Config.MAIL_FROM, "to": [to], "subject": subject, "text": body},
        timeout=20,
    )
    if r.status_code >= 300:
        raise RuntimeError(f"Resend API returned HTTP {r.status_code}")


def send_email(to, subject, body):
    """Send one email synchronously. Returns (status, error)."""
    provider = Config.MAIL_PROVIDER
    if provider == "smtp" and Config.SMTP_HOST:
        _send_smtp(to, subject, body)
        return "SENT", None
    if provider == "resend" and Config.RESEND_API_KEY:
        _send_resend(to, subject, body)
        return "SENT", None
    return "SKIPPED", "Email provider not configured (MAIL_PROVIDER)"


def _record(alert_id, event_type, to, subject, status, error):
    try:
        execute("""INSERT INTO notification_log (alert_id, event_type, recipient, subject, status, error_message)
                   VALUES (:a, :e, :r, :s, :st, :err)""",
                {"a": alert_id, "e": event_type, "r": to[:120], "s": subject[:200], "st": status,
                 "err": (error or "")[:500] or None}, client_id="APP:mail")
        if alert_id and status == "SENT":
            execute("UPDATE system_alerts SET email_sent = 'Y' WHERE alert_id = :a", {"a": alert_id},
                    client_id="APP:mail")
    except Exception as exc:  # pragma: no cover
        log.error("Could not record notification: %s", exc)


def recipients_for(event_type):
    rows = query_all("""SELECT a.email FROM admin_users a
                          LEFT JOIN notification_preferences p ON p.admin_id = a.admin_id AND p.event_type = :e
                         WHERE a.is_active = 'Y' AND a.role IN ('SUPER_ADMIN', 'DBA')
                           AND NVL(p.email_enabled, 'Y') = 'Y'""", {"e": event_type})
    return [r["email"] for r in rows]


def _deliver(event_type, subject, body, alert_id, recipients):
    for to in recipients:
        try:
            status, err = send_email(to, subject, body)
        except Exception as exc:
            status, err = "FAILED", f"{type(exc).__name__}: {exc}"
            log.error("Email to %s failed: %s", to, err)
        _record(alert_id, event_type, to, subject, status, err)


def notify_event(event_type, subject, body, alert_id=None, wait=False):
    """Queue an email to every admin who enabled this event type."""
    try:
        recipients = recipients_for(event_type)
    except AppError as err:
        log.error("Cannot load recipients: %s", err.message)
        return
    if not recipients:
        return
    subject = f"Recovery Guardian: {subject}"
    if wait:
        _deliver(event_type, subject, body, alert_id, recipients)
    else:
        threading.Thread(target=_deliver, args=(event_type, subject, body, alert_id, recipients),
                         daemon=True).start()


def send_test(user_email):
    name, addr = parseaddr(user_email or "")
    if not addr:
        raise AppError("VALIDATION_ERROR", "Your admin account has no email address.", 422)
    try:
        status, err = send_email(addr, "Recovery Guardian: test email",
                                 "This is a test notification from Oracle AI Recovery Guardian.")
    except Exception as exc:
        status, err = "FAILED", f"{type(exc).__name__}: {exc}"
    _record(None, "CRITICAL_ALERT", addr, "Test email", status, err)
    return {"status": status, "error": err, "provider": Config.MAIL_PROVIDER}


def get_preferences(admin_id):
    rows = query_all("SELECT event_type, email_enabled FROM notification_preferences WHERE admin_id = :a",
                     {"a": admin_id})
    current = {r["event_type"]: r["email_enabled"] == "Y" for r in rows}
    return [{"event_type": e, "label": EVENT_LABELS[e], "email_enabled": current.get(e, True)} for e in EVENT_TYPES]


def update_preferences(admin_id, prefs):
    for item in prefs or []:
        e = str(item.get("event_type", "")).upper()
        if e not in EVENT_TYPES:
            raise AppError("VALIDATION_ERROR", f"Unknown event type {e}", 422)
        flag = "Y" if item.get("email_enabled") else "N"
        execute("""MERGE INTO notification_preferences p
                   USING (SELECT :a AS admin_id, :e AS event_type FROM dual) x
                      ON (p.admin_id = x.admin_id AND p.event_type = x.event_type)
                   WHEN MATCHED THEN UPDATE SET email_enabled = :f
                   WHEN NOT MATCHED THEN INSERT (admin_id, event_type, email_enabled) VALUES (:a, :e, :f)""",
                {"a": admin_id, "e": e, "f": flag})
    return get_preferences(admin_id)


def recent_log(limit=20):
    return query_all("""SELECT notif_id, alert_id, event_type, recipient, subject, status, error_message, sent_at
                          FROM notification_log ORDER BY notif_id DESC FETCH FIRST :n ROWS ONLY""",
                     {"n": int(limit)})
