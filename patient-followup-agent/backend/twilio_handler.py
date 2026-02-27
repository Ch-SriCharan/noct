"""
Twilio WhatsApp integration — send messages and parse inbound webhooks.
"""
import os
import logging
from typing import Optional

from twilio.rest import Client
from twilio.request_validator import RequestValidator
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
WHATSAPP_FROM = os.getenv("TWILIO_WHATSAPP_NUMBER", "whatsapp:+14155238886")

twilio_client = Client(ACCOUNT_SID, AUTH_TOKEN)
validator = RequestValidator(AUTH_TOKEN)


def normalize_phone(phone: str) -> str:
    """Ensure phone is E.164 format (strip leading spaces)."""
    return phone.strip()


def whatsapp_number(phone: str) -> str:
    """Wrap a phone number in whatsapp: prefix if not already."""
    pn = normalize_phone(phone)
    if not pn.startswith("whatsapp:"):
        return f"whatsapp:{pn}"
    return pn


def send_whatsapp_message(to_phone: str, body: str) -> Optional[str]:
    """
    Send a WhatsApp message via Twilio.
    Returns the message SID on success, None on failure.
    """
    try:
        message = twilio_client.messages.create(
            from_=WHATSAPP_FROM,
            to=whatsapp_number(to_phone),
            body=body,
        )
        logger.info(f"WhatsApp message sent to {to_phone}. SID: {message.sid}")
        return message.sid
    except Exception as e:
        logger.error(f"Failed to send WhatsApp message to {to_phone}: {e}")
        return None


def send_doctor_alert(
    doctor_phone: str,
    patient_name: str,
    patient_phone: str,
    symptom_summary: str,
    risk_level: str,
    recommended_action: str,
) -> Optional[str]:
    """
    Send an urgent alert to the doctor about a RED-level patient.
    """
    alert_body = (
        f"🚨 *URGENT PATIENT ALERT* 🚨\n\n"
        f"*Patient:* {patient_name}\n"
        f"*Phone:* {patient_phone}\n"
        f"*Risk Level:* {risk_level.upper()}\n\n"
        f"*Symptoms Reported:*\n{symptom_summary}\n\n"
        f"*Recommended Action:*\n{recommended_action}\n\n"
        f"_Please contact this patient immediately._"
    )
    return send_whatsapp_message(doctor_phone, alert_body)


def send_care_tips(patient_phone: str, care_tips: str) -> Optional[str]:
    """
    Send yellow-level care tips back to the patient.
    """
    return send_whatsapp_message(patient_phone, care_tips)


def parse_incoming_webhook(form_data: dict) -> dict:
    """
    Parse Twilio's inbound WhatsApp webhook POST form data.
    Returns a dict with: from_phone, body, message_sid
    """
    raw_from = form_data.get("From", "")
    body = form_data.get("Body", "").strip()
    message_sid = form_data.get("MessageSid", "")

    # Strip "whatsapp:" prefix for storage / lookup
    from_phone = raw_from.replace("whatsapp:", "").strip()

    return {
        "from_phone": from_phone,
        "body": body,
        "message_sid": message_sid,
        "raw_from": raw_from,
    }


def validate_twilio_request(url: str, params: dict, signature: str) -> bool:
    """
    Validate that an incoming request actually came from Twilio.
    Should be used in production; can be skipped for local sandbox testing.
    """
    return validator.validate(url, params, signature)
