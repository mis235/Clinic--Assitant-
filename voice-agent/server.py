# server.py - Dr. Nishita's Clinic voice agent
# Sarvam (ears + voice) + Claude (brain) + Google Sheet (conversation log and appointment requests)
import asyncio, json, os, re, time
from collections import defaultdict, deque
import anthropic, httpx
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

SARVAM = "https://api.sarvam.ai"
SARVAM_HEADERS = {"api-subscription-key": os.environ.get("SARVAM_API_KEY", "")}   # needed only for voice (/talk)
MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-4-5-20251001")
SPEAKER = os.environ.get("SARVAM_SPEAKER")          # a female voice from Sarvam's Voices list
SITE = os.environ.get("SITE_ORIGIN", "https://mis235.github.io")
SHEET_URL = os.environ.get("SHEET_WEBHOOK_URL")      # the Apps Script web app address (optional)
SHEET_SECRET = os.environ.get("SHEET_SECRET", "")
RATE = int(os.environ.get("RATE_LIMIT_PER_HOUR", "30"))   # questions per visitor per hour

PROMPT = open("agent-prompt.txt", encoding="utf-8").read()
KB = open("clinic-knowledge-base.md", encoding="utf-8").read()
SLIDE_IDS = ("acne-scars co2-laser chemical-peels cyst-removal dermafrac dermatight dermal-fillers dermapen4 "
             "earlobe-repair electrocautery gfc hair-exosomes hydrafacial laser-hair-reduction laser-toning mnrf "
             "medifacial mirapeel oxygeneo qr678 skin-biopsy skin-boosters thread-lift cosmelan dutexome "
             "erbium-glass hifu iv-glutathione nail-excision rf-subcision")
VOICE_RULES = (
    "You are speaking out loud. Reply in plain spoken sentences only: no lists, symbols, emojis or markdown. "
    "Write Telugu in Telugu script and Hindi in Devanagari, keeping treatment and brand names in English letters. "
    "Use everyday spoken Hyderabad Telugu, never formal or bookish Telugu. "
    "If the patient wants to book or asks for an appointment, add the tag [BOOK] at the very end. "
    "If your reply is mainly about one treatment that has slides, add [SHOW:id] at the very end, "
    f"using one of these ids: {SLIDE_IDS}. Tags are never spoken."
)
TAG = re.compile(r"\[(BOOK|SHOW:[a-z0-9-]+)\]")

claude = anthropic.AsyncAnthropic()                  # reads ANTHROPIC_API_KEY
http = httpx.AsyncClient(timeout=30, follow_redirects=True)   # Apps Script answers with a redirect
app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=[SITE], allow_methods=["GET", "POST"], allow_headers=["*"])

# A sentence ends at . ! ? or । followed by a space, or at a new line.
# Ends in the first 20 characters are skipped so "Dr. Nishita" is not cut in two.
END = re.compile(r"[.!?।](\s+)|\n")


def cut_sentence(buf: str):
    for m in END.finditer(buf):
        if m.start() >= 20 or buf[m.start()] == "\n":
            return buf[:m.end()].strip(), buf[m.end():]
    return None


async def speech_to_text(audio: bytes, filename: str, lang: str):
    r = await http.post(f"{SARVAM}/speech-to-text", headers=SARVAM_HEADERS,
                        files={"file": (filename, audio)},
                        data={"model": "saaras:v4", "mode": "transcribe",
                              "language_code": lang if lang != "auto" else "unknown"})
    r.raise_for_status()
    j = r.json()
    return j.get("transcript", ""), j.get("language_code") or lang


async def text_to_speech(text: str, lang: str) -> str:
    body = {"text": text, "language_code": lang, "model": "bulbul:v3", "enable_preprocessing": True}
    if SPEAKER:
        body["speaker"] = SPEAKER
    r = await http.post(f"{SARVAM}/text-to-speech", headers=SARVAM_HEADERS, json=body)
    r.raise_for_status()
    return r.json()["audios"][0]                     # base64 WAV


async def to_sheet(row: dict):
    """Send one row to the Google Sheet. Never lets a logging problem break the conversation."""
    if not SHEET_URL:
        return
    try:
        await http.post(SHEET_URL, json={**row, "secret": SHEET_SECRET})
    except Exception:
        pass


_hits: dict = defaultdict(deque)


def allowed(request: Request) -> bool:
    """A simple per-visitor limit so nobody can run up the bill."""
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    now, q = time.time(), _hits[ip]
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= RATE:
        return False
    q.append(now)
    return True


@app.get("/")
async def health():
    """Open the server address in a browser to check it is running."""
    return {"status": "running", "clinic": "Dr. Nishita's Clinic", "claude_key": bool(os.environ.get("ANTHROPIC_API_KEY")),
            "sarvam_key": bool(os.environ.get("SARVAM_API_KEY")), "sheet": bool(SHEET_URL)}


def line(obj) -> str:
    return json.dumps(obj, ensure_ascii=False) + "\n"


@app.post("/talk")
async def talk(request: Request, audio: UploadFile | None = File(None), text: str = Form(""), lang: str = Form("te-IN"),
               history: str = Form("[]"), session: str = Form("")):
    if not allowed(request):
        busy = line({"type": "error", "text": "Lots of questions just now. Please try again in a while, "
                                              "or call +91 93812 19187."})
        return StreamingResponse(iter([busy]), media_type="application/x-ndjson")

    async def run():
        started, channel = time.time(), ("voice" if audio is not None else "text")
        try:
            question, l = text.strip(), lang
            if audio is not None:
                question, l = await speech_to_text(await audio.read(), audio.filename or "q.webm", lang)
            if l in ("auto", "unknown", None):
                l = "te-IN"
            yield line({"type": "you", "text": question, "lang": l})
            if not question:
                yield line({"type": "done"}); return

            messages = json.loads(history)[-12:] + [{"role": "user", "content": question}]
            system = [
                {"type": "text", "text": PROMPT},
                {"type": "text", "text": "# Clinic knowledge base\n\n" + KB,
                 "cache_control": {"type": "ephemeral"}},       # cached: cheap and fast after the first call
                {"type": "text", "text": f"{VOICE_RULES} The patient is speaking language code {l}."},
            ]
            queue: asyncio.Queue = asyncio.Queue()
            tags: set = set()

            async def speak(sent: str):
                tags.update(TAG.findall(sent))
                sent = TAG.sub("", sent).strip()
                if sent:   # start the voice for this sentence while Claude keeps writing
                    await queue.put((sent, asyncio.create_task(text_to_speech(sent, l))))

            async def think():
                buf = ""
                async with claude.messages.stream(model=MODEL, max_tokens=300,
                                                  system=system, messages=messages) as s:
                    async for delta in s.text_stream:
                        buf += delta
                        while (cut := cut_sentence(buf)):
                            sent, buf = cut
                            await speak(sent)
                await speak(buf)
                await queue.put(None)

            thinker = asyncio.create_task(think())
            reply = []
            while (item := await queue.get()) is not None:
                sent, voice = item
                reply.append(sent)
                yield line({"type": "text", "text": sent})
                try:
                    yield line({"type": "audio", "b64": await voice})
                except Exception:
                    pass                                 # text still shows if one voice clip fails
            await thinker
            show = next((t[5:] for t in tags if t.startswith("SHOW:") and t[5:] in SLIDE_IDS.split()), None)
            if show:
                yield line({"type": "show", "id": show})
            if "BOOK" in tags:
                yield line({"type": "book"})
            yield line({"type": "done"})
            asyncio.create_task(to_sheet({
                "type": "turn", "session": session[:40], "channel": channel, "lang": l,
                "question": question, "answer": " ".join(reply), "slides": show or "",
                "wants_booking": "yes" if "BOOK" in tags else "", "seconds": round(time.time() - started, 1),
                "model": MODEL}))
        except Exception as e:
            yield line({"type": "error", "text": "Sorry, something went wrong. Please call +91 93812 19187.",
                        "detail": str(e)[:200]})

    return StreamingResponse(run(), media_type="application/x-ndjson")


@app.post("/appointment")
async def appointment(request: Request, name: str = Form(...), phone: str = Form(...), treatment: str = Form(""),
                      date: str = Form(""), time_pref: str = Form(""), notes: str = Form(""),
                      lang: str = Form(""), session: str = Form(""), consent: str = Form("")):
    if not allowed(request):
        return JSONResponse({"ok": False, "error": "Please try again later, or call +91 93812 19187."}, 429)
    digits = re.sub(r"\D", "", phone)[-10:]
    if len(name.strip()) < 2 or not re.fullmatch(r"[6-9]\d{9}", digits):
        return JSONResponse({"ok": False, "error": "Please enter your name and a 10-digit mobile number."}, 400)
    if consent != "yes":
        return JSONResponse({"ok": False, "error": "Please tick the box so the clinic can call you."}, 400)
    await to_sheet({"type": "appointment", "name": name.strip()[:80], "phone": "+91 " + digits,
                    "treatment": treatment[:80], "date": date[:20], "time": time_pref[:30],
                    "notes": notes[:300], "lang": lang[:8], "session": session[:40]})
    return {"ok": True}


# AI skin analysis (photo + quick history) - see skin.py
import skin  # noqa: E402
skin.setup(app, claude, to_sheet, allowed)
