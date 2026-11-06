"""Append-only audit trail. Never stores passwords, tokens or API keys."""
import logging
import re

from flask import has_request_context, request

log = logging.getLogger(__name__)

_SECRET_RE = re.compile(r"(password|passwd|token|api[_-]?key|secret)\s*[=:]\s*\S+", re.I)


def sanitize(text, limit=2000):
    if text is None:
        return None
    text = _SECRET_RE.sub(r"\1=***", str(text))
    return text[:limit]


def _client_ip():
    if has_request_context():
        return (request.remote_addr or "")[:45]
    return None


def log_audit(user, operation, status, target_table=None, target_id=None, affected_rows=None,
              duration_ms=None, details=None, username=None):
    """Write one audit row in its own transaction. Failures are logged, not raised,
    so auditing can never break the operation being audited."""
    from src.database.pool import execute  # local import avoids a cycle
    try:
        execute(
            """INSERT INTO audit_logs (admin_id, username, operation, target_table, target_id, status,
                                       affected_rows, duration_ms, ip_address, details)
               VALUES (:aid, :uname, :op, :tt, :tid, :st, :nrows, :dur, :ip, :det)""",
            {
                "aid": (user or {}).get("admin_id"),
                "uname": (username or (user or {}).get("username") or "")[:40] or None,
                "op": operation[:40], "tt": target_table,
                "tid": None if target_id is None else str(target_id)[:50],
                "st": status, "nrows": affected_rows, "dur": duration_ms,
                "ip": _client_ip(), "det": sanitize(details),
            },
            client_id="APP:audit",
        )
    except Exception as exc:  # pragma: no cover - logging must never fail the caller
        log.error("Audit write failed for %s: %s", operation, exc)


def list_audit(page=1, size=50, operation=None, username=None, status=None, date_from=None, date_to=None):
    from src.database.pool import query_all, query_value
    where, p = [], {}
    if operation:
        where.append("operation = :op")
        p["op"] = operation.upper()[:40]
    if username:
        where.append("UPPER(username) LIKE :un")
        p["un"] = f"%{username.upper()[:40]}%"
    if status:
        where.append("status = :st")
        p["st"] = status.upper()[:8]
    if date_from:
        where.append("created_at >= TO_TIMESTAMP(:df, 'YYYY-MM-DD\"T\"HH24:MI')")
        p["df"] = date_from[:16] if "T" in date_from else date_from[:10] + "T00:00"
    if date_to:
        where.append("created_at <= TO_TIMESTAMP(:dt, 'YYYY-MM-DD\"T\"HH24:MI')")
        p["dt"] = date_to[:16] if "T" in date_to else date_to[:10] + "T23:59"
    w = (" WHERE " + " AND ".join(where)) if where else ""
    page, size = max(1, int(page)), max(1, min(200, int(size)))
    total = query_value(f"SELECT COUNT(*) FROM audit_logs{w}", p)
    rows = query_all(
        f"""SELECT audit_id, username, operation, target_table, target_id, status, affected_rows,
                   duration_ms, ip_address, details, created_at
              FROM audit_logs{w} ORDER BY audit_id DESC OFFSET :off ROWS FETCH NEXT :lim ROWS ONLY""",
        dict(p, off=(page - 1) * size, lim=size))
    ops = query_all("SELECT DISTINCT operation FROM audit_logs ORDER BY operation")
    return {"page": page, "size": size, "total": int(total or 0), "rows": rows,
            "operations": [o["operation"] for o in ops]}
