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

## Skin analysis (skin.py)

- `/analyze` takes one face photo (JPEG, base64) and the patient's quick history, and returns a cosmetic skin report from Claude (model: SKIN_MODEL, default claude-sonnet-5-5).
- Pharmacy products come only from `products.json` (fill it from `products-template.csv`, approved by Dr. Nishita). Pregnancy-unsafe products are removed for pregnant or breastfeeding patients; no products are shown when the report says to see the doctor, or for patients under 16.
- If the patient ticks "share", the photo is saved to a private Google Drive folder ("Skin analysis photos") and a row is added to the **Skin analyses** tab, with columns:
  Time, Report code, Name, Mobile, Age, Skin type, Concerns, Needs doctor, Doctor summary, History, Products, Photo link, Status, Staff notes.
- Website: set `server` in `config.js` (site root) to this server's address to switch the Skin Analysis tab on. Staff can preview the flow with a sample result at `…/Clinic--Assitant-/?demo=1#skin`.
