"""APScheduler jobs: scheduled backups, anomaly scans, periodic verification.

Intervals are read from SYSTEM_SETTINGS and re-applied whenever settings change.
The scheduler runs inside the Flask process (run with use_reloader=False so it
is never started twice).
"""
import logging

from apscheduler.schedulers.background import BackgroundScheduler

from src.database.errors import AppError
from src.monitoring import settings as cfg

log = logging.getLogger(__name__)
_scheduler = None


def _scheduled_backup():
    from src.backup.service import create_backup
    try:
        create_backup("SCHEDULED", None, "Scheduled backup")
    except AppError as err:
        log.error("Scheduled backup failed: %s", err.message)


def _anomaly_scan():
    from src.monitoring.anomaly import run_detection
    try:
        created = run_detection()
        if created:
            log.info("Anomaly scan created %d alert(s)", len(created))
    except AppError as err:
        log.warning("Anomaly scan skipped: %s", err.message)
    except Exception:
        log.exception("Anomaly scan crashed")


def _verify_all():
    from src.backup.integrity import verify_all
    try:
        verify_all(None)
    except AppError as err:
        log.warning("Scheduled verification skipped: %s", err.message)


def apply_schedule():
    """(Re)configure interval jobs from settings."""
    if _scheduler is None:
        return {"running": False}
    try:
        backup_every = int(cfg.get("backup.interval_minutes") or 0)
        verify_every = int(cfg.get("backup.verify_interval_minutes") or 0)
    except AppError:
        backup_every, verify_every = 0, 0
    for job_id, minutes, fn in (("scheduled_backup", backup_every, _scheduled_backup),
                                ("verify_all", verify_every, _verify_all)):
        if _scheduler.get_job(job_id):
            _scheduler.remove_job(job_id)
        if minutes > 0:
            _scheduler.add_job(fn, "interval", minutes=minutes, id=job_id, max_instances=1, coalesce=True)
    return status()


def status():
    if _scheduler is None:
        return {"running": False, "jobs": []}
    return {"running": _scheduler.running, "jobs": [
        {"id": j.id, "next_run": j.next_run_time.isoformat() if j.next_run_time else None,
         "interval_minutes": int(j.trigger.interval.total_seconds() // 60) if hasattr(j.trigger, "interval") else None}
        for j in _scheduler.get_jobs()]}


def start():
    global _scheduler
    if _scheduler is not None:
        return
    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(_anomaly_scan, "interval", minutes=1, id="anomaly_scan", max_instances=1, coalesce=True)
    _scheduler.start()
    apply_schedule()
    log.info("Scheduler started: %s", status())


def shutdown():
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
