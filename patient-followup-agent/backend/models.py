from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum


class RiskLevel(str, Enum):
    green = "green"
    yellow = "yellow"
    red = "red"


# ─── Request Models ───────────────────────────────────────────────────────────

class PatientCreate(BaseModel):
    name: str = Field(..., example="Jane Doe")
    phone: str = Field(..., example="+14155551234", description="E.164 format, e.g. +14155551234")
    surgery_type: str = Field(..., example="Appendectomy")
    surgery_date: str = Field(..., example="2026-02-24", description="ISO date YYYY-MM-DD")
    doctor_phone: str = Field(..., example="+14155555678", description="Doctor's WhatsApp number in E.164 format")


# ─── Response Models ──────────────────────────────────────────────────────────

class CheckInResponse(BaseModel):
    id: int
    patient_id: int
    day: int
    sent_at: Optional[datetime]
    patient_reply: Optional[str]
    risk_level: Optional[RiskLevel]
    symptom_summary: Optional[str]
    recommended_action: Optional[str]
    escalated: bool

    class Config:
        from_attributes = True


class AlertResponse(BaseModel):
    id: int
    patient_id: int
    patient_name: str
    patient_phone: str
    symptom_summary: str
    risk_level: str
    recommended_action: str
    sent_at: datetime
    doctor_phone: str

    class Config:
        from_attributes = True


class PatientResponse(BaseModel):
    id: int
    name: str
    phone: str
    surgery_type: str
    surgery_date: str
    doctor_phone: str
    created_at: datetime
    latest_risk_level: Optional[RiskLevel]

    class Config:
        from_attributes = True


class PatientHistoryResponse(BaseModel):
    patient: PatientResponse
    check_ins: List[CheckInResponse]
    alerts: List[AlertResponse]


# ─── Agent / Internal Models ──────────────────────────────────────────────────

class AgentAnalysis(BaseModel):
    risk_level: RiskLevel
    symptom_summary: str
    recommended_action: str
    escalate_to_doctor: bool
    pain_level: Optional[int] = None
    fever_detected: Optional[bool] = None
    mobility_status: Optional[str] = None
