# skin.py - AI skin analysis for Dr. Nishita's Clinic
# The patient's photo and short history go to Claude (vision). Claude returns a structured,
# cosmetic (not diagnostic) report. Products come ONLY from the clinic's own pharmacy list.
import base64, json, os, random, re, string, time
from fastapi import Body, Request
from fastapi.responses import JSONResponse

SKIN_MODEL = os.environ.get("SKIN_MODEL", "claude-sonnet-5-5")
CATALOG_FILE = os.environ.get("PRODUCTS_FILE", "products.json")
TREATMENT_IDS = ["acne-scars", "co2-laser", "chemical-peels", "dermafrac", "dermapen4", "dermal-fillers",
                 "skin-boosters", "hydrafacial", "oxygeneo", "mirapeel", "medifacial", "laser-toning",
                 "laser-hair-reduction", "mnrf", "cosmelan", "iv-glutathione", "hifu", "dermatight",
                 "thread-lift", "erbium-glass", "rf-subcision", "gfc", "qr678", "hair-exosomes", "dutexome"]
CONCERNS = ["acne", "pigmentation", "tanning", "dark_circles", "open_pores", "redness", "fine_lines",
            "dullness", "uneven_texture", "acne_scars", "dehydration", "other"]
LANGS = {"en": "English", "hi": "simple everyday Hindi", "te": "everyday spoken Hyderabad Telugu"}


def load_catalog():
    try:
        with open(CATALOG_FILE, encoding="utf-8") as f:
            return json.load(f).get("products", [])
    except FileNotFoundError:
        return []


REPORT_TOOL = {
    "name": "skin_report",
    "description": "Return the cosmetic skin assessment for this patient.",
    "input_schema": {
        "type": "object",
        "properties": {
            "photo_ok": {"type": "boolean", "description": "False if the face is not clearly visible, too dark, blurred, filtered or heavily made up."},
            "photo_issue": {"type": "string", "description": "If photo_ok is false: one short, friendly instruction to retake it."},
            "skin_type": {"type": "string", "enum": ["oily", "dry", "combination", "normal", "sensitive", "unclear"]},
            "skin_type_reason": {"type": "string", "description": "One sentence, plain words, using what is visible and what the patient said."},
            "concerns": {"type": "array", "maxItems": 6, "items": {"type": "object", "properties": {
                "key": {"type": "string", "enum": CONCERNS},
                "label": {"type": "string", "description": "Short patient-friendly name, e.g. 'Pigmentation on cheeks'."},
                "severity": {"type": "string", "enum": ["mild", "moderate", "marked"]},
                "note": {"type": "string", "description": "One short sentence."}},
                "required": ["key", "label", "severity", "note"]}},
            "needs_doctor": {"type": "boolean", "description": "True if anything should be seen by the dermatologist before products or treatments."},
            "doctor_reasons": {"type": "array", "items": {"type": "string"}},
            "routine_morning": {"type": "array", "maxItems": 4, "items": {"type": "string"}, "description": "Generic steps by category, e.g. 'Gentle gel cleanser'."},
            "routine_evening": {"type": "array", "maxItems": 4, "items": {"type": "string"}},
            "product_ids": {"type": "array", "maxItems": 4, "items": {"type": "string"}, "description": "Only ids from the clinic pharmacy list."},
            "product_reasons": {"type": "object", "additionalProperties": {"type": "string"}, "description": "id -> one short reason."},
            "treatment_ids": {"type": "array", "maxItems": 3, "items": {"type": "string", "enum": TREATMENT_IDS}},
            "patient_summary": {"type": "string", "description": "2-3 warm sentences for the patient, in the requested language."},
            "doctor_summary": {"type": "string", "description": "Short clinical-style note in English for Dr. Nishita: findings, history highlights, cautions."}},
        "required": ["photo_ok", "skin_type", "skin_type_reason", "concerns", "needs_doctor", "routine_morning",
                     "routine_evening", "product_ids", "treatment_ids", "patient_summary", "doctor_summary"]}}

RULES = """You are the skin-analysis assistant of Dr. Nishita's Clinic for Skin, Hair & Aesthetics, Hyderabad.
You look at one face photo and a short history, and give a COSMETIC skin assessment to help the patient
and the dermatologist. You are not a doctor and this is not a diagnosis.

Rules:
- Describe only what is visible. Use plain words. Never name a disease as a diagnosis; say "signs that
  Dr. Nishita should check" instead.
- Set needs_doctor to true, and recommend no products, if you see or the patient mentions: a mole or spot
  that is changing, bleeding, itching or irregular; an open sore; sudden widespread rash, swelling or
  blistering; painful, deep or cystic acne; infection; patches of colour loss; hair loss in patches;
  any reaction to a treatment; or if the patient is under 16.
- Products: choose only from the clinic pharmacy list below, by id, and only ones whose skin types and
  concerns match. Never invent a product or brand. If pregnant or breastfeeding, never choose a product
  marked pregnancy_safe=false. If the list is empty, return no product ids.
- Routine steps are generic categories (cleanser, moisturiser, sunscreen SPF 50, etc.). Never suggest
  prescription medicines (for example retinoids like tretinoin, hydroquinone, antibiotics, steroids).
- Use the history: recent sun or beach travel suggests tanning care and strict sunscreen; an event within
  14 days means gentle care only and no new strong actives or peels before it; allergies and sensitivity
  mean fragrance-free, simple products.
- Treatments: suggest up to 3 clinic treatments that commonly help the visible concerns, always to be
  confirmed by Dr. Nishita.
- If the photo is unclear, set photo_ok to false with one friendly instruction, and keep the rest minimal.
- Always call the skin_report tool."""


def report_code():
    return "SK-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=5))


def setup(app, claude, to_sheet, allowed):
    @app.post("/analyze")
    async def analyze(request: Request, body: dict = Body(...)):
        if not allowed(request):
            return JSONResponse({"ok": False, "error": "Too many requests. Please try again later."}, 429)
        img = re.sub(r"^data:image/\w+;base64,", "", str(body.get("image", "")))
        try:
            raw = base64.b64decode(img, validate=True)
        except Exception:
            return JSONResponse({"ok": False, "error": "Please take or upload a photo."}, 400)
        if not (5_000 < len(raw) < 5_000_000):
            return JSONResponse({"ok": False, "error": "Please use a clear photo under 5 MB."}, 400)
        media = "image/png" if raw[:4] == b"\x89PNG" else "image/jpeg"
        h = body.get("history") or {}
        if not isinstance(h, dict):
            h = {}
        lang = body.get("lang") if body.get("lang") in LANGS else "en"
        catalog = load_catalog()
        listing = json.dumps([{k: p.get(k) for k in ("id", "name", "brand", "category", "skin_types", "concerns",
                                                     "pregnancy_safe")} for p in catalog], ensure_ascii=False)
        history_text = json.dumps({k: str(v)[:300] for k, v in h.items()}, ensure_ascii=False)
        started = time.time()
        try:
            msg = await claude.messages.create(
                model=SKIN_MODEL, max_tokens=1500,
                system=[{"type": "text", "text": RULES},
                        {"type": "text", "text": "Clinic pharmacy list (JSON): " + listing,
                         "cache_control": {"type": "ephemeral"}}],
                tools=[REPORT_TOOL], tool_choice={"type": "tool", "name": "skin_report"},
                messages=[{"role": "user", "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": media, "data": img}},
                    {"type": "text", "text": f"Patient history: {history_text}\n"
                                             f"Write patient_summary in {LANGS[lang]}. Write everything else in English."}]}])
            r = next(b.input for b in msg.content if getattr(b, "type", "") == "tool_use")
        except Exception as e:
            return JSONResponse({"ok": False, "error": "The analysis could not be completed. Please try again.",
                                 "detail": str(e)[:200]}, 502)

        # Safety net: keep only real catalogue products, respect pregnancy, no products if a doctor is needed
        by_id = {p.get("id"): p for p in catalog}
        pregnant = str(h.get("pregnancy", "")).lower().startswith("yes")
        ids = [] if r.get("needs_doctor") or not r.get("photo_ok", True) else r.get("product_ids", [])
        products = []
        for pid in ids:
            p = by_id.get(pid)
            if p and not (pregnant and p.get("pregnancy_safe") is False):
                products.append({**p, "reason": (r.get("product_reasons") or {}).get(pid, "")})
        r["products"] = products[:4]
        r["treatment_ids"] = [t for t in r.get("treatment_ids", []) if t in TREATMENT_IDS][:3]
        try:
            age = int(re.sub(r"\D", "", str(h.get("age", ""))) or 0)
        except ValueError:
            age = 0
        if 0 < age < 16:
            r["needs_doctor"], r["products"] = True, []
            r.setdefault("doctor_reasons", []).append("Patients under 16 should be seen by the doctor.")
        r["code"] = report_code()
        r["ok"] = True

        if body.get("share") == "yes" and r.get("photo_ok", True):
            await to_sheet({"type": "skin", "code": r["code"], "name": str(h.get("name", ""))[:80],
                            "phone": str(h.get("phone", ""))[:20], "age": str(h.get("age", ""))[:5],
                            "skin_type": r.get("skin_type"),
                            "concerns": ", ".join(f"{c['label']} ({c['severity']})" for c in r.get("concerns", [])),
                            "needs_doctor": "yes" if r.get("needs_doctor") else "",
                            "doctor_summary": r.get("doctor_summary", ""), "history": history_text,
                            "products": ", ".join(p.get("name", "") for p in r["products"]),
                            "seconds": round(time.time() - started, 1), "image_b64": img})
        r.pop("product_reasons", None)
        return r
