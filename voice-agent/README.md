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
