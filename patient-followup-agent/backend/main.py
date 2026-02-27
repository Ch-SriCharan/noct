"""
FastAPI application — all routes for the Autonomous Patient Follow-up Agent.
"""
import os
import logging
from datetime import datetime, timedelta
from typing import List

from fastapi import FastAPI, Depends, HTTPException, Request, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from dotenv import load_dotenv

from .database import (
    init_db,
    get_db,
    create_patient,
    get_all_patients,
    get_patient_by_id,
    get_patient_by_phone,
    get_check_ins_for_patient,
    get_all_alerts,
    get_alerts_for_patient,
    get_latest_risk_level,
    get_pending_check_in,
    update_check_in_reply,
    create_alert,
    create_check_in,
)
from .models import (
    PatientCreate,
    PatientResponse,
    PatientHistoryResponse,
    CheckInResponse,
    AlertResponse,
    RiskLevel,
)
from .agent import analyze_patient_reply, generate_care_tips
from .twilio_handler import send_care_tips, send_doctor_alert, parse_incoming_webhook
from .scheduler import schedule_patient_checkins, start_scheduler, shutdown_scheduler, get_scheduled_jobs

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s — %(message)s")
logger = logging.getLogger(__name__)

# ─── App setup ────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Autonomous Patient Follow-up Agent",
    description="AI-powered post-surgery patient monitoring via WhatsApp",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Mount frontend static files ──────────────────────────────────────────────

_FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend")

if os.path.isdir(_FRONTEND_DIR):
    app.mount("/static", StaticFiles(directory=_FRONTEND_DIR), name="static")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def serve_dashboard():
    """Serve the frontend dashboard."""
    index_path = os.path.join(_FRONTEND_DIR, "index.html")
    if not os.path.isfile(index_path):
        return HTMLResponse(content="<h1>Frontend not found</h1>", status_code=404)
    with open(index_path, "r") as f:
        return HTMLResponse(content=f.read())


# ─── Lifecycle events ─────────────────────────────────────────────────────────

@app.on_event("startup")
def startup_event():
    init_db()
    start_scheduler()
    logger.info("Database initialized and scheduler started.")


@app.on_event("shutdown")
def shutdown_event():
    shutdown_scheduler()


# ─── Routes: Patients ─────────────────────────────────────────────────────────

@app.post("/patients", response_model=PatientResponse, status_code=201, tags=["Patients"])
def add_patient(payload: PatientCreate, db: Session = Depends(get_db)):
    """
    Register a new patient and schedule WhatsApp check-ins at Day 1, 3, and 7.
    """
    # Prevent duplicate phone numbers
    existing = get_patient_by_phone(db, payload.phone)
    if existing:
        raise HTTPException(status_code=409, detail="A patient with this phone number already exists.")

    patient = create_patient(
        db,
        name=payload.name,
        phone=payload.phone,
        surgery_type=payload.surgery_type,
        surgery_date=payload.surgery_date,
        doctor_phone=payload.doctor_phone,
    )

    # Schedule WhatsApp check-ins
    schedule_patient_checkins(patient.id, payload.surgery_date)

    return PatientResponse(
        id=patient.id,
        name=patient.name,
        phone=patient.phone,
        surgery_type=patient.surgery_type,
        surgery_date=patient.surgery_date,
        doctor_phone=patient.doctor_phone,
        created_at=patient.created_at,
        latest_risk_level=None,
    )


@app.get("/patients", response_model=List[PatientResponse], tags=["Patients"])
def list_patients(db: Session = Depends(get_db)):
    """
    List all patients with their latest risk level.
    """
    patients = get_all_patients(db)
    result = []
    for p in patients:
        latest_risk = get_latest_risk_level(db, p.id)
        result.append(
            PatientResponse(
                id=p.id,
                name=p.name,
                phone=p.phone,
                surgery_type=p.surgery_type,
                surgery_date=p.surgery_date,
                doctor_phone=p.doctor_phone,
                created_at=p.created_at,
                latest_risk_level=RiskLevel(latest_risk) if latest_risk else None,
            )
        )
    return result


@app.get("/patients/{patient_id}/history", response_model=PatientHistoryResponse, tags=["Patients"])
def patient_history(patient_id: int, db: Session = Depends(get_db)):
    """
    Full conversation and risk history for a specific patient.
    """
    patient = get_patient_by_id(db, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found.")

    check_ins = get_check_ins_for_patient(db, patient_id)
    alerts = get_alerts_for_patient(db, patient_id)
    latest_risk = get_latest_risk_level(db, patient_id)

    patient_resp = PatientResponse(
        id=patient.id,
        name=patient.name,
        phone=patient.phone,
        surgery_type=patient.surgery_type,
        surgery_date=patient.surgery_date,
        doctor_phone=patient.doctor_phone,
        created_at=patient.created_at,
        latest_risk_level=RiskLevel(latest_risk) if latest_risk else None,
    )

    check_in_resps = [
        CheckInResponse(
            id=c.id,
            patient_id=c.patient_id,
            day=c.day,
            sent_at=c.sent_at,
            patient_reply=c.patient_reply,
            risk_level=RiskLevel(c.risk_level) if c.risk_level else None,
            symptom_summary=c.symptom_summary,
            recommended_action=c.recommended_action,
            escalated=c.escalated,
        )
        for c in check_ins
    ]

    alert_resps = [
        AlertResponse(
            id=a.id,
            patient_id=a.patient_id,
            patient_name=a.patient_name,
            patient_phone=a.patient_phone,
            symptom_summary=a.symptom_summary,
            risk_level=a.risk_level,
            recommended_action=a.recommended_action,
            sent_at=a.sent_at,
            doctor_phone=a.doctor_phone,
        )
        for a in alerts
    ]

    return PatientHistoryResponse(
        patient=patient_resp,
        check_ins=check_in_resps,
        alerts=alert_resps,
    )


# ─── Routes: Alerts ───────────────────────────────────────────────────────────

@app.get("/alerts", response_model=List[AlertResponse], tags=["Alerts"])
def list_alerts(db: Session = Depends(get_db)):
    """
    List all doctor alerts that have been fired (red-level escalations).
    """
    alerts = get_all_alerts(db)
    return [
        AlertResponse(
            id=a.id,
            patient_id=a.patient_id,
            patient_name=a.patient_name,
            patient_phone=a.patient_phone,
            symptom_summary=a.symptom_summary,
            risk_level=a.risk_level,
            recommended_action=a.recommended_action,
            sent_at=a.sent_at,
            doctor_phone=a.doctor_phone,
        )
        for a in alerts
    ]


# ─── Routes: Twilio Webhook ───────────────────────────────────────────────────

@app.post("/webhook/whatsapp", tags=["Webhook"])
async def whatsapp_webhook(request: Request, db: Session = Depends(get_db)):
    """
    Twilio webhook endpoint for incoming WhatsApp messages from patients.
    Parses the message, runs Claude risk analysis, and takes appropriate action.
    """
    try:
        form_data = await request.form()
        form_dict = dict(form_data)
    except Exception as e:
        logger.error(f"Failed to parse webhook form data: {e}")
        raise HTTPException(status_code=400, detail="Invalid request format.")

    parsed = parse_incoming_webhook(form_dict)
    from_phone = parsed["from_phone"]
    body = parsed["body"]

    logger.info(f"Inbound WhatsApp from {from_phone}: '{body}'")

    if not body:
        return JSONResponse(content={"status": "ignored", "reason": "empty message"})

    # Identify patient by phone number
    patient = get_patient_by_phone(db, from_phone)
    if not patient:
        logger.warning(f"Received message from unknown number: {from_phone}")
        return JSONResponse(
            content={"status": "ignored", "reason": "unknown sender"},
            status_code=200,
        )

    # Find the most recent pending check-in for this patient
    pending = get_pending_check_in(db, patient.id)
    if not pending:
        # Create an ad-hoc check-in entry for unscheduled replies
        logger.info(f"No pending check-in for {patient.name}. Creating ad-hoc entry.")
        pending = create_check_in(db, patient_id=patient.id, day=0)

    # Calculate days since surgery for context
    try:
        surgery_date = datetime.strptime(patient.surgery_date, "%Y-%m-%d")
        days_since = (datetime.utcnow() - surgery_date).days
    except ValueError:
        days_since = pending.day if pending.day else 0

    # ── Claude analysis ──────────────────────────────────────────────────────
    try:
        analysis = analyze_patient_reply(
            patient_name=patient.name,
            surgery_type=patient.surgery_type,
            surgery_day=days_since,
            patient_message=body,
        )
    except Exception as e:
        logger.error(f"Agent analysis failed: {e}")
        return JSONResponse(
            content={"status": "error", "detail": "Agent analysis failed."},
            status_code=500,
        )

    risk = analysis.risk_level.value
    escalated = analysis.escalate_to_doctor

    # ── Persist the reply + analysis ─────────────────────────────────────────
    update_check_in_reply(
        db,
        check_in_id=pending.id,
        reply=body,
        risk_level=risk,
        symptom_summary=analysis.symptom_summary,
        recommended_action=analysis.recommended_action,
        escalated=escalated,
    )

    # ── Risk-based action logic ───────────────────────────────────────────────
    if risk == "green":
        logger.info(f"Patient {patient.name} is GREEN. Logging response, no immediate action.")
        # Next scheduled check-in already queued by APScheduler
        return JSONResponse(content={
            "status": "ok",
            "risk_level": risk,
            "patient": patient.name,
            "action": "logged",
        })

    elif risk == "yellow":
        logger.info(f"Patient {patient.name} is YELLOW. Sending care tips.")
        care_tips = generate_care_tips(patient.surgery_type, analysis.symptom_summary)
        send_care_tips(patient.phone, care_tips)
        return JSONResponse(content={
            "status": "ok",
            "risk_level": risk,
            "patient": patient.name,
            "action": "care_tips_sent",
        })

    elif risk == "red":
        logger.warning(f"Patient {patient.name} is RED. Alerting doctor immediately!")

        # Send WhatsApp alert to doctor
        send_doctor_alert(
            doctor_phone=patient.doctor_phone,
            patient_name=patient.name,
            patient_phone=patient.phone,
            symptom_summary=analysis.symptom_summary,
            risk_level=risk,
            recommended_action=analysis.recommended_action,
        )

        # Persist alert record
        create_alert(
            db,
            patient_id=patient.id,
            patient_name=patient.name,
            patient_phone=patient.phone,
            symptom_summary=analysis.symptom_summary,
            risk_level=risk,
            recommended_action=analysis.recommended_action,
            doctor_phone=patient.doctor_phone,
        )

        return JSONResponse(content={
            "status": "ok",
            "risk_level": risk,
            "patient": patient.name,
            "action": "doctor_alerted",
        })

    return JSONResponse(content={"status": "ok", "risk_level": risk})


# ─── Routes: Scheduler / Admin ────────────────────────────────────────────────

@app.get("/scheduler/jobs", tags=["Admin"])
def list_jobs():
    """List all currently scheduled APScheduler jobs."""
    return {"jobs": get_scheduled_jobs()}


# ─── Seed data ────────────────────────────────────────────────────────────────

@app.post("/seed", tags=["Admin"])
def seed_demo_patients(db: Session = Depends(get_db)):
    """
    Seed 3 demo patients with varying recovery profiles.
    Use past surgery dates so check-ins fire quickly (demonstrating the scheduler).
    """
    today = datetime.utcnow()
    demo_patients = [
        {
            "name": "Alice Johnson",
            "phone": "+15550001001",
            "surgery_type": "Laparoscopic Appendectomy",
            "surgery_date": (today - timedelta(days=0)).strftime("%Y-%m-%d"),
            "doctor_phone": "+15550009999",
        },
        {
            "name": "Bob Martinez",
            "phone": "+15550002002",
            "surgery_type": "Knee Arthroscopy",
            "surgery_date": (today - timedelta(days=2)).strftime("%Y-%m-%d"),
            "doctor_phone": "+15550009999",
        },
        {
            "name": "Carol Smith",
            "phone": "+15550003003",
            "surgery_type": "Open Cholecystectomy",
            "surgery_date": (today - timedelta(days=6)).strftime("%Y-%m-%d"),
            "doctor_phone": "+15550009999",
        },
    ]

    created = []
    skipped = []
    for data in demo_patients:
        existing = get_patient_by_phone(db, data["phone"])
        if existing:
            skipped.append(data["name"])
            continue
        patient = create_patient(db, **data)
        schedule_patient_checkins(patient.id, data["surgery_date"])
        created.append({"id": patient.id, "name": patient.name, "surgery_type": patient.surgery_type})

    return {
        "status": "ok",
        "created": created,
        "skipped": skipped,
        "message": (
            "Demo patients created. Check-ins for past surgery dates will fire in ~10-30 seconds. "
            "Use /patients to see all patients and /scheduler/jobs to see scheduled jobs."
        ),
    }


# ─── Health check ─────────────────────────────────────────────────────────────

@app.get("/health", tags=["Health"])
def health():
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}
