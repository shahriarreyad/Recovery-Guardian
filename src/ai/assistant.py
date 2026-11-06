"""AI Recovery Assistant orchestration: context -> Gemini (or fallback) -> validation."""
import logging
import threading
import time
from collections import deque

from src.ai import context_builder, fallback, gemini_client, validator
from src.database.errors import AppError
from src.monitoring.audit import log_audit

log = logging.getLogger(__name__)

MAX_QUESTION = 500
RATE_LIMIT = 10          # questions per admin per minute
_calls = {}
_lock = threading.Lock()


def _rate_limit(admin_id):
    now = time.time()
    with _lock:
        q = _calls.setdefault(admin_id, deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= RATE_LIMIT:
            raise AppError("RATE_LIMITED", "Too many questions. Please wait a minute.", 429)
        q.append(now)


def status():
    return {"gemini_configured": gemini_client.available(),
            "mode": "gemini" if gemini_client.available() else "fallback"}


def ask(question, user):
    question = (question or "").strip()
    if not question:
        raise AppError("VALIDATION_ERROR", "Please type a question.", 422)
    if len(question) > MAX_QUESTION:
        raise AppError("VALIDATION_ERROR", f"Questions are limited to {MAX_QUESTION} characters.", 422)
    _rate_limit(user["admin_id"])

    ctx = context_builder.build_context()
    mode, ai_error, ai = "fallback", None, None
    if gemini_client.available():
        try:
            ai = gemini_client.ask(question, ctx)
            mode = "gemini"
        except Exception as exc:
            ai_error = type(exc).__name__
            log.warning("Gemini unavailable, using fallback: %s", exc)

    if mode == "gemini":
        recommendation = validator.validate(ai.get("recommended_backup_id"))
        answer = ai["answer"]
        confidence = ai.get("confidence", "MEDIUM")
        refs = ai.get("referenced_ids") or []
    else:
        recommendation = validator.validate(None)
        answer = fallback.answer(question, ctx, recommendation)
        confidence = "RULE_BASED"
        refs = []

    log_audit(user, "AI_QUERY", "SUCCESS", details=f"mode={mode} q={question[:100]}")
    return {"mode": mode, "answer": answer, "confidence": confidence, "referenced_ids": refs,
            "recommendation": recommendation, "ai_error": ai_error,
            "disclaimer": "The assistant only reads metadata. It cannot run SQL or restore data. "
                          "Every restore requires the Recovery Preview confirmation."}
