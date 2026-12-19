# Priya voice agent (Sarvam + Claude + Google Sheet)

Server and patient page for the real voice agent. Full steps are in the build guide.

| File | What it is |
| --- | --- |
| server.py | FastAPI server: /talk (speech or text in, streamed text + voice out) and /appointment |
| requirements.txt | Python packages |
| agent-prompt.txt, clinic-knowledge-base.md | Priya's rules and the clinic facts |
| voice.html | Patient page; set SERVER to the server address |
| Code.gs | Google Apps Script that writes Conversations and Appointments rows to the sheet |

Start command: `uvicorn server:app --host 0.0.0.0 --port $PORT`

Settings (environment variables): ANTHROPIC_API_KEY, SARVAM_API_KEY, SARVAM_SPEAKER, CLAUDE_MODEL,
SITE_ORIGIN, SHEET_WEBHOOK_URL, SHEET_SECRET, RATE_LIMIT_PER_HOUR (default 30). Never put keys in these files.

## Skin & hair analysis (skin.py)

- `/analyze` takes `area` ("skin" or "hair"), up to 3 photos (`images`, JPEG base64) and the patient's quick history, and returns a cosmetic report from Claude (model: SKIN_MODEL, default claude-sonnet-5-5). Face: skin type. Hair: scalp condition, density and pattern.
- Pharmacy products come only from `products.json` (fill it from `products-template.csv`, approved by Dr. Nishita; `area` is skin, hair or both). Pregnancy-unsafe products are removed for pregnant or breastfeeding patients; no products are shown when the report says to see the doctor, or for patients under 16.
- If the patient ticks "share", the photos go to a private Google Drive folder ("Skin and hair analysis photos") and a row is added to the **Skin & hair analyses** tab.

## Google Sheet (Code.gs)

Tabs and headings are created automatically the first time each is used:
- **Appointments**: Time, Reference, Visit type (New consultation / Follow-up visit), Patient name, Patient age, Booked for (Myself or relationship), Booked by, Contact mobile, Treatment or concern, Previous visit, Preferred date, Preferred time, Notes, Source, Status, Handled by, Staff notes.
- **Conversations** and **Skin & hair analyses**.

Appointment requests can come straight from the website without the server: put the Apps Script /exec address in `sheet` in `config.js`. Each mobile number can send at most 3 requests an hour.

## Website settings (config.js in the site root)

`window.CLINIC_CONFIG = { server: "", sheet: "" }`
- `sheet`: saves every appointment request to the Appointments tab and emails the clinic.
- `server`: switches on Skin & Hair Analysis (and is where the full AI assistant will run).
- Staff preview with sample reports: `…/Clinic--Assitant-/?demo=1#skin`.
