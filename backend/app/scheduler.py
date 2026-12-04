"""APScheduler background jobs for daily reminders (07:00 IST) and nightly backups (02:00 IST)."""

import logging
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import get_config
from app.database import SessionLocal
from app.services.backup import create_sqlite_backup
from app.services.membership import IST
from app.services.reminders import generate_daily_reminders

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def run_daily_reminders_job() -> None:
    """Execute daily reminder generation in an isolated DB session."""
    db = SessionLocal()
    try:
        summary = generate_daily_reminders(db)
        logger.info("Daily reminder job finished: %s", summary)
    except Exception:
        logger.exception("Daily reminder job failed")
    finally:
        db.close()


def run_nightly_backup_job() -> None:
    """Execute SQLite backup with 14-day retention."""
    cfg = get_config()
    try:
        backup_path = create_sqlite_backup(cfg.database_url, cfg.backup_dir, retention_days=14)
        logger.info("Nightly SQLite backup written to %s", backup_path)
    except FileNotFoundError:
        logger.info("Skipping SQLite backup (non-SQLite or missing DB file).")
    except Exception:
        logger.exception("Nightly SQLite backup failed")


def start_scheduler() -> None:
    """Start APScheduler with 07:00 IST reminder job and 02:00 IST backup job."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return

    sched = BackgroundScheduler(timezone=IST)
    sched.add_job(
        run_daily_reminders_job,
        trigger=CronTrigger(hour=7, minute=0, timezone=IST),
        id="daily_whatsapp_reminders",
        replace_existing=True,
    )
    sched.add_job(
        run_nightly_backup_job,
        trigger=CronTrigger(hour=2, minute=0, timezone=IST),
        id="nightly_sqlite_backup",
        replace_existing=True,
    )
    sched.start()
    _scheduler = sched
    logger.info("APScheduler started (IST timezone).")


def stop_scheduler() -> None:
    """Shut down APScheduler cleanly."""
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
