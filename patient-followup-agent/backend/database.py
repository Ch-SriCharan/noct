"""
SQLite database setup using SQLAlchemy (sync) with all CRUD helpers.
"""
import os
from datetime import datetime
from typing import Optional, List

from sqlalchemy import (
    create_engine, Column, Integer, String, Boolean,
    DateTime, Text, ForeignKey, func
)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship, Session
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./patients.db")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},  # needed for SQLite
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# ─── ORM Models ───────────────────────────────────────────────────────────────

class Patient(Base):
    __tablename__ = "patients"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    phone = Column(String(50), unique=True, nullable=False)
    surgery_type = Column(String(200), nullable=False)
    surgery_date = Column(String(20), nullable=False)   # ISO date string
    doctor_phone = Column(String(50), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    check_ins = relationship("CheckIn", back_populates="patient", cascade="all, delete-orphan")
    alerts = relationship("Alert", back_populates="patient", cascade="all, delete-orphan")


class CheckIn(Base):
    __tablename__ = "check_ins"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    day = Column(Integer, nullable=False)              # 1, 3, or 7
    sent_at = Column(DateTime, nullable=True)
    patient_reply = Column(Text, nullable=True)
    risk_level = Column(String(20), nullable=True)     # green / yellow / red
    symptom_summary = Column(Text, nullable=True)
    recommended_action = Column(Text, nullable=True)
    escalated = Column(Boolean, default=False)

    patient = relationship("Patient", back_populates="check_ins")


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    patient_name = Column(String(200), nullable=False)
    patient_phone = Column(String(50), nullable=False)
    symptom_summary = Column(Text, nullable=False)
    risk_level = Column(String(20), nullable=False)
    recommended_action = Column(Text, nullable=False)
    sent_at = Column(DateTime, default=datetime.utcnow)
    doctor_phone = Column(String(50), nullable=False)

    patient = relationship("Patient", back_populates="alerts")


# ─── DB Dependency ────────────────────────────────────────────────────────────

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    Base.metadata.create_all(bind=engine)


# ─── CRUD Helpers ─────────────────────────────────────────────────────────────

# Patients

def create_patient(db: Session, name: str, phone: str, surgery_type: str,
                   surgery_date: str, doctor_phone: str) -> Patient:
    patient = Patient(
        name=name,
        phone=phone,
        surgery_type=surgery_type,
        surgery_date=surgery_date,
        doctor_phone=doctor_phone,
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)
    return patient


def get_patient_by_id(db: Session, patient_id: int) -> Optional[Patient]:
    return db.query(Patient).filter(Patient.id == patient_id).first()


def get_patient_by_phone(db: Session, phone: str) -> Optional[Patient]:
    return db.query(Patient).filter(Patient.phone == phone).first()


def get_all_patients(db: Session) -> List[Patient]:
    return db.query(Patient).order_by(Patient.created_at.desc()).all()


# Check-ins

def create_check_in(db: Session, patient_id: int, day: int) -> CheckIn:
    check_in = CheckIn(patient_id=patient_id, day=day, sent_at=datetime.utcnow())
    db.add(check_in)
    db.commit()
    db.refresh(check_in)
    return check_in


def get_pending_check_in(db: Session, patient_id: int) -> Optional[CheckIn]:
    """Return the latest check-in that has been sent but has no reply yet."""
    return (
        db.query(CheckIn)
        .filter(
            CheckIn.patient_id == patient_id,
            CheckIn.sent_at != None,       # noqa: E711
            CheckIn.patient_reply == None, # noqa: E711
        )
        .order_by(CheckIn.sent_at.desc())
        .first()
    )


def get_check_ins_for_patient(db: Session, patient_id: int) -> List[CheckIn]:
    return (
        db.query(CheckIn)
        .filter(CheckIn.patient_id == patient_id)
        .order_by(CheckIn.sent_at.asc())
        .all()
    )


def update_check_in_reply(
    db: Session,
    check_in_id: int,
    reply: str,
    risk_level: str,
    symptom_summary: str,
    recommended_action: str,
    escalated: bool,
) -> Optional[CheckIn]:
    check_in = db.query(CheckIn).filter(CheckIn.id == check_in_id).first()
    if not check_in:
        return None
    check_in.patient_reply = reply
    check_in.risk_level = risk_level
    check_in.symptom_summary = symptom_summary
    check_in.recommended_action = recommended_action
    check_in.escalated = escalated
    db.commit()
    db.refresh(check_in)
    return check_in


def mark_check_in_sent(db: Session, check_in_id: int) -> Optional[CheckIn]:
    check_in = db.query(CheckIn).filter(CheckIn.id == check_in_id).first()
    if not check_in:
        return None
    check_in.sent_at = datetime.utcnow()
    db.commit()
    db.refresh(check_in)
    return check_in


# Alerts

def create_alert(
    db: Session,
    patient_id: int,
    patient_name: str,
    patient_phone: str,
    symptom_summary: str,
    risk_level: str,
    recommended_action: str,
    doctor_phone: str,
) -> Alert:
    alert = Alert(
        patient_id=patient_id,
        patient_name=patient_name,
        patient_phone=patient_phone,
        symptom_summary=symptom_summary,
        risk_level=risk_level,
        recommended_action=recommended_action,
        doctor_phone=doctor_phone,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert


def get_all_alerts(db: Session) -> List[Alert]:
    return db.query(Alert).order_by(Alert.sent_at.desc()).all()


def get_alerts_for_patient(db: Session, patient_id: int) -> List[Alert]:
    return (
        db.query(Alert)
        .filter(Alert.patient_id == patient_id)
        .order_by(Alert.sent_at.desc())
        .all()
    )


# Utility

def get_latest_risk_level(db: Session, patient_id: int) -> Optional[str]:
    result = (
        db.query(CheckIn.risk_level)
        .filter(CheckIn.patient_id == patient_id, CheckIn.risk_level != None)  # noqa: E711
        .order_by(CheckIn.sent_at.desc())
        .first()
    )
    return result[0] if result else None
