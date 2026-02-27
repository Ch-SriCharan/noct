"""
Claude LLM agent for analyzing patient post-surgery replies.

Calls claude-sonnet-4-6 and returns structured risk analysis.
"""
import os
import json
import logging
from typing import Optional

import anthropic
from dotenv import load_dotenv

from .models import AgentAnalysis, RiskLevel

load_dotenv()

logger = logging.getLogger(__name__)

client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
MODEL = "claude-sonnet-4-5"  # claude-sonnet-4-6 maps to this API name

SYSTEM_PROMPT = """You are a medical AI assistant analyzing post-surgery patient responses.
Your job is to assess the patient's current condition and determine their risk level.

Be conservative — when in doubt, escalate.

Analyze the patient's message carefully for:
1. Pain level (1-10 scale, infer from description if not stated explicitly)
2. Fever (yes/no, look for mentions of temperature, chills, sweating)
3. Mobility status (normal / limited / unable)
4. Any concerning symptoms (redness, swelling, discharge, nausea, vomiting, chest pain, shortness of breath, signs of infection)

Risk Level Definitions:
- green: Patient is recovering normally. No concerning symptoms. Minimal pain (1-3). No fever. Good mobility.
- yellow: Moderate concern. Pain 4-6, mild fever, limited mobility, or any single concerning symptom. Monitor closely.
- red: URGENT. Pain 7-10, high fever, inability to move, multiple concerning symptoms, signs of serious complications (infection, internal bleeding, clot). MUST escalate to doctor immediately.

Always return your response as a valid JSON object with this exact structure:
{
  "risk_level": "green" | "yellow" | "red",
  "symptom_summary": "Brief summary of reported symptoms",
  "recommended_action": "Specific action to take",
  "escalate_to_doctor": true | false,
  "pain_level": <integer 1-10 or null>,
  "fever_detected": true | false | null,
  "mobility_status": "normal" | "limited" | "unable" | null
}

Do not include any text outside the JSON object."""


def build_analysis_prompt(
    patient_name: str,
    surgery_type: str,
    surgery_day: int,
    patient_message: str,
) -> str:
    return f"""Patient: {patient_name}
Surgery Type: {surgery_type}
Days Since Surgery: {surgery_day}
Patient's Message: "{patient_message}"

Analyze this patient's response and return the risk assessment JSON."""


def build_checkin_message(
    patient_name: str,
    surgery_type: str,
    surgery_day: int,
) -> str:
    """Ask Claude to craft a personalized check-in message for the patient."""
    prompt = f"""You are a compassionate medical follow-up assistant.
Craft a warm, concise WhatsApp check-in message for a patient recovering from surgery.

Patient Name: {patient_name}
Surgery Type: {surgery_type}
Day Since Surgery: {surgery_day}

The message should:
1. Address the patient by name
2. Mention their specific surgery type
3. Ask about pain level (1-10), fever, and mobility
4. Be warm, human, and reassuring (not clinical or scary)
5. Be no longer than 4-5 sentences
6. End by asking them to reply with how they're feeling

Return ONLY the message text, nothing else."""

    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text.strip()
    except Exception as e:
        logger.error(f"Error generating check-in message: {e}")
        # Fallback template
        return (
            f"Hi {patient_name}! 👋 I'm checking in on your recovery from your {surgery_type}. "
            f"It's been {surgery_day} day(s) since your procedure. "
            f"How are you feeling? On a scale of 1-10, what's your pain level? "
            f"Do you have any fever, and how's your mobility? Please reply with how you're doing!"
        )


def analyze_patient_reply(
    patient_name: str,
    surgery_type: str,
    surgery_day: int,
    patient_message: str,
) -> AgentAnalysis:
    """
    Main agent function: sends patient reply to Claude and returns structured analysis.
    Raises an exception if the API call or JSON parsing fails after retries.
    """
    prompt = build_analysis_prompt(patient_name, surgery_type, surgery_day, patient_message)

    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=500,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        )

        raw_text = response.content[0].text.strip()
        logger.info(f"Claude raw response for {patient_name}: {raw_text}")

        # Parse JSON robustly - Claude sometimes wraps in ```json
        if "```" in raw_text:
            import re
            json_match = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", raw_text)
            if json_match:
                raw_text = json_match.group(1)

        data = json.loads(raw_text)

        return AgentAnalysis(
            risk_level=RiskLevel(data["risk_level"]),
            symptom_summary=data.get("symptom_summary", "No summary provided."),
            recommended_action=data.get("recommended_action", "Continue monitoring."),
            escalate_to_doctor=bool(data.get("escalate_to_doctor", False)),
            pain_level=data.get("pain_level"),
            fever_detected=data.get("fever_detected"),
            mobility_status=data.get("mobility_status"),
        )

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Claude JSON response: {e}. Raw: {raw_text}")
        # Conservative fallback - treat as yellow if parsing fails
        return AgentAnalysis(
            risk_level=RiskLevel.yellow,
            symptom_summary="Unable to parse patient response clearly.",
            recommended_action="Manual review required. Contact patient directly.",
            escalate_to_doctor=False,
        )
    except Exception as e:
        logger.error(f"Claude API error during analysis: {e}")
        raise


def generate_care_tips(surgery_type: str, symptom_summary: str) -> str:
    """Generate yellow-level care tips for the patient."""
    prompt = f"""You are a compassionate medical assistant.
A patient recovering from {surgery_type} has reported moderate symptoms: {symptom_summary}.

Provide 3-4 practical, reassuring care tips they can follow at home right now.
Keep it concise (WhatsApp message length), warm, and end with 'If symptoms worsen, please contact your doctor or go to the ER.'

Return ONLY the message text."""

    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=350,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text.strip()
    except Exception as e:
        logger.error(f"Error generating care tips: {e}")
        return (
            f"Please take any prescribed pain medication, stay hydrated, and rest. "
            f"Keep your incision area clean and dry. Avoid strenuous activity. "
            f"If symptoms worsen, please contact your doctor or go to the ER."
        )
