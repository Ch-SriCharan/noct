# Autonomous Patient Follow-up Agent

An AI-powered post-surgery patient monitoring system that uses **Claude AI** to analyze patient responses and **Twilio WhatsApp** to send automated check-ins and doctor alerts.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend API | FastAPI |
| Database | SQLite + SQLAlchemy |
| AI Agent | Anthropic Claude (claude-sonnet-4-5) |
| Messaging | Twilio WhatsApp API |
| Scheduling | APScheduler |

---

## Project Structure

```
patient-followup-agent/
├── backend/
│   ├── __init__.py
│   ├── main.py              # FastAPI app — all routes
│   ├── agent.py             # Claude LLM risk analysis
│   ├── twilio_handler.py    # Twilio WhatsApp integration
│   ├── scheduler.py         # APScheduler check-in jobs
│   ├── database.py          # SQLite setup + CRUD
│   └── models.py            # Pydantic models
├── .env.example
└── README.md
```

---

## Setup

### 1. Clone and install dependencies

```bash
cd patient-followup-agent
python -m venv venv
source venv/bin/activate     # Windows: venv\Scripts\activate
pip install fastapi uvicorn sqlalchemy anthropic twilio apscheduler python-dotenv
```

### 2. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` with your credentials:

```env
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=your_auth_token
TWILIO_WHATSAPP_NUMBER=whatsapp:+14155238886

ANTHROPIC_API_KEY=sk-ant-xxxxxxxxxxxx

DATABASE_URL=sqlite:///./patients.db
```

### 3. Twilio WhatsApp Sandbox Setup

1. Go to [Twilio Console → Messaging → Try it out → Send a WhatsApp message](https://console.twilio.com/us1/develop/sms/try-it-out/whatsapp-learn)
2. Follow the steps to join the sandbox (text the join code to the sandbox number)
3. Under **Sandbox Settings**, set the webhook URL for "A message comes in":
   ```
   https://<your-ngrok-url>/webhook/whatsapp
   ```

#### For local development, expose your server with ngrok:
```bash
ngrok http 8000
```

### 4. Run the server

```bash
cd patient-followup-agent
uvicorn backend.main:app --reload --port 8000
```

The API will be available at `http://localhost:8000`.

Interactive docs: `http://localhost:8000/docs`

---

## API Reference

### Patients

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/patients` | Add a new patient + schedule check-ins |
| `GET` | `/patients` | List all patients with latest risk level |
| `GET` | `/patients/{id}/history` | Full conversation + risk history |

### Alerts

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/alerts` | All doctor alerts fired (red-level escalations) |

### Webhook

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/webhook/whatsapp` | Twilio inbound message webhook |

### Admin

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/seed` | Seed 3 demo patients |
| `GET` | `/scheduler/jobs` | List scheduled jobs |
| `GET` | `/health` | Health check |

---

## Quick Demo

### 1. Seed demo patients

```bash
curl -X POST http://localhost:8000/seed
```

This creates 3 patients with staggered surgery dates. Since the dates are in the past, check-in messages will fire within ~10-30 seconds (will send actual WhatsApp messages if Twilio credentials are configured).

### 2. Add a patient manually

```bash
curl -X POST http://localhost:8000/patients \
  -H "Content-Type: application/json" \
  -d '{
    "name": "John Doe",
    "phone": "+14155551234",
    "surgery_type": "Hernia Repair",
    "surgery_date": "2026-02-27",
    "doctor_phone": "+14155559999"
  }'
```

### 3. Simulate a patient reply (local test)

```bash
curl -X POST http://localhost:8000/webhook/whatsapp \
  -F "From=whatsapp:+14155551234" \
  -F "Body=I have severe pain level 9 and a fever of 102F. Can barely move." \
  -F "MessageSid=SM_test_001"
```

Expected: Claude analyzes the reply, returns `red` risk level, fires a WhatsApp alert to the doctor.

### 4. List all patients

```bash
curl http://localhost:8000/patients
```

### 5. View patient history

```bash
curl http://localhost:8000/patients/1/history
```

---

## How It Works

```
Surgery Date
    │
    ├── Day 1 ──▶ APScheduler fires ──▶ Claude crafts message ──▶ Twilio sends WhatsApp
    ├── Day 3 ──▶ APScheduler fires ──▶ Claude crafts message ──▶ Twilio sends WhatsApp
    └── Day 7 ──▶ APScheduler fires ──▶ Claude crafts message ──▶ Twilio sends WhatsApp

Patient replies on WhatsApp
    │
    └── Twilio webhook ──▶ POST /webhook/whatsapp
            │
            ├── Claude analyzes reply ──▶ risk_level = green  ──▶ Log, done
            │                         ──▶ risk_level = yellow ──▶ Send care tips to patient
            │                         ──▶ risk_level = red    ──▶ Alert doctor immediately!
            │
            └── Persist to SQLite (check_ins, alerts tables)
```

---

## Risk Level Logic

| Level | Criteria | Action |
|---|---|---|
| 🟢 **Green** | Pain 1-3, no fever, good mobility | Log and schedule next check-in |
| 🟡 **Yellow** | Pain 4-6, mild symptoms, limited mobility | Send care tips to patient via WhatsApp |
| 🔴 **Red** | Pain 7-10, fever, serious symptoms, infection signs | Immediately alert doctor via WhatsApp |

---

## Notes

- The Claude model used is `claude-sonnet-4-5` (the API identifier for claude-sonnet-4-6).
- All environment variables are loaded via `python-dotenv` from `.env`.
- SQLite database file (`patients.db`) is created automatically on first run.
- CORS is enabled for all origins — restrict in production.
