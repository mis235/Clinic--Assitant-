# skin.py - AI skin & hair analysis for Dr. Nishita's Clinic
# The patient's photo(s) and short history go to Claude (vision). Claude returns a structured,
# cosmetic (not diagnostic) report. Products come ONLY from the clinic's own pharmacy list.
import base64, json, os, random, re, string, time
from fastapi import Body, Request
from fastapi.responses import JSONResponse

SKIN_MODEL = os.environ.get("SKIN_MODEL", "claude-sonnet-5-5")
CATALOG_FILE = os.environ.get("PRODUCTS_FILE", "products.json")
LANGS = {"en": "English", "hi": "simple everyday Hindi", "te": "everyday spoken Hyderabad Telugu"}

AREAS = {
    "skin": {
        "treatments": ["acne-scars", "co2-laser", "chemical-peels", "dermafrac", "dermapen4", "dermal-fillers",
                       "skin-boosters", "hydrafacial", "oxygeneo", "mirapeel", "medifacial", "laser-toning",
                       "laser-hair-reduction", "mnrf", "cosmelan", "iv-glutathione", "hifu", "dermatight",
                       "thread-lift", "erbium-glass", "rf-subcision"],
        "concerns": ["acne", "pigmentation", "tanning", "dark_circles", "open_pores", "redness", "fine_lines",
                     "dullness", "uneven_texture", "acne_scars", "dehydration", "other"],
        "result_enum": ["oily", "dry", "combination", "normal", "sensitive", "unclear"],
        "result_desc": "Skin type.",
        "rules": """Face skin. Set needs_doctor to true, and recommend no products, if you see or the patient
mentions: a mole or spot that is changing, bleeding, itching or irregular; an open sore; sudden widespread
rash, swelling or blistering; painful, deep or cystic acne; infection; patches of colour loss; or a reaction
to a treatment. Recent sun or beach travel suggests tanning care and strict sunscreen. An event within 14 days
means gentle care only and no new strong actives or peels before it.""",
    },
    "hair": {
        "treatments": ["gfc", "qr678", "hair-exosomes", "dutexome"],
        "concerns": ["hair_fall", "diffuse_thinning", "receding_hairline", "crown_thinning", "patchy_loss",
                     "dandruff", "oily_scalp", "dry_scalp", "scalp_redness", "breakage", "premature_greying", "other"],
        "result_enum": ["healthy", "oily", "dry", "flaky", "inflamed", "unclear"],
        "result_desc": "Scalp condition.",
        "rules": """Hair and scalp. Also describe hair density in the reason (normal, mildly reduced, reduced)
and the pattern if visible (diffuse, frontal, crown, patchy). Set needs_doctor to true, and recommend no
products, if you see or the patient mentions: round or patchy bald spots; shiny or scarred bald areas; scalp
sores, pus, crusting, pain or marked redness; sudden heavy shedding after fever, illness, surgery, delivery or
new medicines; hair loss with irregular periods, acne or facial hair (possible hormonal cause); eyebrow or
beard loss; or any hair loss in a child. Mention that thyroid, iron, vitamin D and hormonal levels may need
testing when the history suggests it, without naming a diagnosis. Never suggest prescription medicines
(for example minoxidil, finasteride, steroid lotions or antifungal prescriptions).""",
    },
}


def load_catalog():
    try:
        with open(CATALOG_FILE, encoding="utf-8") as f:
            return json.load(f).get("products", [])
    except FileNotFoundError:
        return []


def report_tool(area):
    a = AREAS[area]
    return {
        "name": "report",
        "description": f"Return the cosmetic {area} assessment for this patient.",
        "input_schema": {
            "type": "object",
            "properties": {
                "photo_ok": {"type": "boolean", "description": "False if the area is not clearly visible, too dark, blurred, filtered or covered."},
                "photo_issue": {"type": "string", "description": "If photo_ok is false: one short, friendly instruction to retake it."},
                "result": {"type": "string", "enum": a["result_enum"], "description": a["result_desc"]},
                "result_reason": {"type": "string", "description": "One or two sentences, plain words, using what is visible and what the patient said."},
                "concerns": {"type": "array", "maxItems": 6, "items": {"type": "object", "properties": {
                    "key": {"type": "string", "enum": a["concerns"]},
                    "label": {"type": "string", "description": "Short patient-friendly name, e.g. 'Thinning at the crown'."},
                    "severity": {"type": "string", "enum": ["mild", "moderate", "marked"]},
                    "note": {"type": "string", "description": "One short sentence."}},
                    "required": ["key", "label", "severity", "note"]}},
                "needs_doctor": {"type": "boolean"},
                "doctor_reasons": {"type": "array", "items": {"type": "string"}},
                "routine_morning": {"type": "array", "maxItems": 4, "items": {"type": "string"}, "description": "Generic care steps by category."},
                "routine_evening": {"type": "array", "maxItems": 4, "items": {"type": "string"}},
                "lifestyle": {"type": "array", "maxItems": 3, "items": {"type": "string"}, "description": "Short, practical tips (sleep, diet, sun, hair styling)."},
                "product_ids": {"type": "array", "maxItems": 4, "items": {"type": "string"}, "description": "Only ids from the clinic pharmacy list."},
                "product_reasons": {"type": "object", "additionalProperties": {"type": "string"}},
                "treatment_ids": {"type": "array", "maxItems": 3, "items": {"type": "string", "enum": a["treatments"]}},
                "patient_summary": {"type": "string", "description": "2-3 warm sentences for the patient, in the requested language."},
                "doctor_summary": {"type": "string", "description": "Short clinical-style note in English for Dr. Nishita: findings, history highlights, cautions."}},
            "required": ["photo_ok", "result", "result_reason", "concerns", "needs_doctor", "routine_morning",
                         "routine_evening", "product_ids", "treatment_ids", "patient_summary", "doctor_summary"]}}


BASE_RULES = """You are the skin and hair analysis assistant of Dr. Nishita's Clinic for Skin, Hair & Aesthetics,
Hyderabad. You look at the patient's photo(s) and short history and give a COSMETIC assessment to help the
patient and the dermatologist. You are not a doctor and this is not a diagnosis.

Always:
- Describe only what is visible. Use plain words. Never name a disease as a diagnosis; say "signs that
  Dr. Nishita should check" instead.
- If the patient is under 16, set needs_doctor to true and recommend no products.
- Products: choose only from the clinic pharmacy list, by id, matching the area, skin or scalp type and
  concerns. Never invent a product or brand. If pregnant or breastfeeding, never choose a product marked
  pregnancy_safe=false. If the list has nothing suitable, return no product ids.
- Routine steps are generic categories. Never suggest prescription medicines.
- Allergies or sensitivity mean fragrance-free, simple products.
- Treatments: up to 3 clinic treatments that commonly help, always to be confirmed by Dr. Nishita.
- If the photos are unclear, set photo_ok to false with one friendly instruction, and keep the rest minimal.
- Always call the report tool.

For this analysis:
"""


def report_code(area):
    return ("HR-" if area == "hair" else "SK-") + "".join(random.choices(string.ascii_uppercase + string.digits, k=5))


def setup(app, claude, to_sheet, allowed):
    @app.post("/analyze")
    async def analyze(request: Request, body: dict = Body(...)):
        if not allowed(request):
            return JSONResponse({"ok": False, "error": "Too many requests. Please try again later."}, 429)
        area = body.get("area") if body.get("area") in AREAS else "skin"
        images = body.get("images") or ([body["image"]] if body.get("image") else [])
        blocks, clean = [], []
        for img in images[:3]:
            img = re.sub(r"^data:image/\w+;base64,", "", str(img))
            try:
                raw = base64.b64decode(img, validate=True)
            except Exception:
                return JSONResponse({"ok": False, "error": "Please take or upload a photo."}, 400)
            if not (5_000 < len(raw) < 5_000_000):
                return JSONResponse({"ok": False, "error": "Please use clear photos under 5 MB each."}, 400)
            media = "image/png" if raw[:4] == b"\x89PNG" else "image/jpeg"
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": media, "data": img}})
            clean.append(img)
        if not blocks:
            return JSONResponse({"ok": False, "error": "Please take or upload a photo."}, 400)
        h = body.get("history") if isinstance(body.get("history"), dict) else {}
        lang = body.get("lang") if body.get("lang") in LANGS else "en"
        catalog = [p for p in load_catalog() if p.get("area", "skin") in (area, "both")]
        listing = json.dumps([{k: p.get(k) for k in ("id", "name", "brand", "category", "skin_types", "concerns",
                                                     "pregnancy_safe")} for p in catalog], ensure_ascii=False)
        history_text = json.dumps({k: str(v)[:300] for k, v in h.items()}, ensure_ascii=False)
        started = time.time()
        try:
            msg = await claude.messages.create(
                model=SKIN_MODEL, max_tokens=1600,
                system=[{"type": "text", "text": BASE_RULES + AREAS[area]["rules"]},
                        {"type": "text", "text": "Clinic pharmacy list (JSON): " + listing}],
                tools=[report_tool(area)], tool_choice={"type": "tool", "name": "report"},
                messages=[{"role": "user", "content": blocks + [
                    {"type": "text", "text": f"Area: {area}. Patient history: {history_text}\n"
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
        r["treatment_ids"] = [t for t in r.get("treatment_ids", []) if t in AREAS[area]["treatments"]][:3]
        age = int((re.findall(r"\d+", str(h.get("age", ""))) or ["0"])[0])
        if 0 < age < 16:
            r["needs_doctor"], r["products"] = True, []
            r.setdefault("doctor_reasons", []).append("Patients under 16 should be seen by the doctor.")
        r.update(ok=True, area=area, code=report_code(area))
        r["skin_type"], r["skin_type_reason"] = r.get("result"), r.get("result_reason")   # older pages

        if body.get("share") == "yes" and r.get("photo_ok", True):
            await to_sheet({"type": "analysis", "area": area, "code": r["code"], "name": str(h.get("name", ""))[:80],
                            "phone": str(h.get("phone", ""))[:20], "age": str(h.get("age", ""))[:5],
                            "result": f"{'Scalp' if area == 'hair' else 'Skin'}: {r.get('result')}",
                            "concerns": ", ".join(f"{c['label']} ({c['severity']})" for c in r.get("concerns", [])),
                            "needs_doctor": "yes" if r.get("needs_doctor") else "",
                            "doctor_summary": r.get("doctor_summary", ""), "history": history_text,
                            "products": ", ".join(p.get("name", "") for p in r["products"]),
                            "seconds": round(time.time() - started, 1), "images": clean})
        r.pop("product_reasons", None)
        return r
