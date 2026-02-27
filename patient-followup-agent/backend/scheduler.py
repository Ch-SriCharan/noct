"""
APScheduler setup for automated WhatsApp check-ins at Day 1, Day 3, Day 7.
"""
import logging
from datetime import datetime, timedelta
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.date import DateTrigger
from apscheduler.jobstores.memory import MemoryJobStore

from .database import SessionLocal, get_patient_by_id, create_check_in, mark_check_in_sent
from .agent import build_checkin_message
from . import twilio_handler

logger = logging.getLogger(__name__)

CHECK_IN_DAYS = [1, 3, 7]

scheduler = BackgroundScheduler(
    jobstores={"default": MemoryJobStore()},
    job_defaults={"coalesce": False, "max_instances": 3},
)


# ─── Core job function ────────────────────────────────────────────────────────

def send_scheduled_checkin(patient_id: int, day: int):
    """
    APScheduler job: sends a WhatsApp check-in message to the patient
    and records it in the database.
    """
    db = SessionLocal()
    try:
        patient = get_patient_by_id(db, patient_id)
        if not patient:
            logger.warning(f"Scheduled check-in: patient {patient_id} not found.")
            return

        # Craft personalized message via Claude
        message = build_checkin_message(
            patient_name=patient.name,
            surgery_type=patient.surgery_type,
            surgery_day=day,
        )

        # Record check-in BEFORE sending (so we have an id)
        check_in = create_check_in(db, patient_id=patient_id, day=day)

        # Send via Twilio
        sid = twilio_handler.send_whatsapp_message(patient.phone, message)
        if sid:
            logger.info(
                f"Day-{day} check-in sent to {patient.name} ({patient.phone}). SID: {sid}"
            )
        else:
            logger.error(f"Failed to send Day-{day} check-in to {patient.name}.")

        mark_check_in_sent(db, check_in.id)

    except Exception as e:
        logger.error(f"Error in send_scheduled_checkin for patient {patient_id}, day {day}: {e}")
    finally:
        db.close()


# ─── Scheduling helpers ───────────────────────────────────────────────────────

def schedule_patient_checkins(patient_id: int, surgery_date_str: str):
    """
    Schedule Day 1, Day 3, and Day 7 check-in jobs for a patient.
    surgery_date_str: ISO date string e.g. '2026-02-24'
    """
    try:
        surgery_date = datetime.strptime(surgery_date_str, "%Y-%m-%d")
    except ValueError:
        logger.error(f"Invalid surgery date format: {surgery_date_str}. Expected YYYY-MM-DD.")
        return

    for day in CHECK_IN_DAYS:
        # Schedule at 9:00 AM on the target day
        run_at = surgery_date + timedelta(days=day)
        run_at = run_at.replace(hour=9, minute=0, second=0, microsecond=0)

        # If the scheduled time is in the past (demo / seeding), run in 10 seconds
        now = datetime.utcnow()
        if run_at < now:
            run_at = now + timedelta(seconds=10 + (day * 5))
            logger.info(
                f"Surgery date in past. Scheduling Day-{day} check-in for "
                f"patient {patient_id} in ~{10 + day * 5} seconds."
            )

        job_id = f"checkin_p{patient_id}_d{day}"

        # Remove existing job if rescheduling
        if scheduler.get_job(job_id):
            scheduler.remove_job(job_id)

        scheduler.add_job(
            send_scheduled_checkin,
            trigger=DateTrigger(run_date=run_at),
            args=[patient_id, day],
            id=job_id,
            name=f"Patient {patient_id} Day {day} check-in",
            replace_existing=True,
        )
        logger.info(f"Scheduled Day-{day} check-in for patient {patient_id} at {run_at} UTC.")


def cancel_patient_checkins(patient_id: int):
    """Remove all scheduled jobs for a patient."""
    for day in CHECK_IN_DAYS:
        job_id = f"checkin_p{patient_id}_d{day}"
        job = scheduler.get_job(job_id)
        if job:
            scheduler.remove_job(job_id)
            logger.info(f"Removed job {job_id}.")


def get_scheduled_jobs() -> list:
    """Return info about all currently scheduled jobs."""
    jobs = []
    for job in scheduler.get_jobs():
        jobs.append({
            "id": job.id,
            "name": job.name,
            "next_run_time": str(job.next_run_time),
        })
    return jobs


def start_scheduler():
    if not scheduler.running:
        scheduler.start()
        logger.info("APScheduler started.")


def shutdown_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("APScheduler shut down.")
