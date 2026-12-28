import base64
import datetime
import hashlib
import hmac
import io
import json
import os
import re
import sqlite3
import time
import urllib.parse
import urllib.request

from docx import Document
from flask import Flask, jsonify, make_response, redirect, render_template_string, request, send_file
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt
from reportlab.pdfgen import canvas

try:
    from google import genai as genai_new
    from google.genai import types as genai_types
except Exception:
    genai_new = None
    genai_types = None

try:
    import google.generativeai as genai_legacy
except Exception:
    genai_legacy = None

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "arian-ai-secret-key-2026")

DB_PATH = os.environ.get("DB_PATH", "arian_ai.db")

FREE_DAILY_LIMIT = 5
VIP_DAILY_LIMIT = 10
SUBSCRIPTION_PRICE = "۴۰۰,۰۰۰ تومان"
CARD_NUMBER = "6037991241576150"
RUBIKA_ID = "@Aryanyasin13911394"

ADMIN_PIN = os.environ.get("ADMIN_PIN", "13911394")
ADMIN_COOKIE_NAME = "arian_admin_auth"
ADMIN_MAX_FAILS = 5
ADMIN_LOCK_SECONDS = 300
ADMIN_FAILED_ATTEMPTS = {}

GOOGLE_VERIFICATION_META = os.environ.get("GOOGLE_VERIFICATION_META", "")

GEMINI_CHAT_MODEL = os.environ.get("GEMINI_CHAT_MODEL", "gemini-3.1-flash-lite-preview")
GEMINI_IMAGE_MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image-preview")

KLING_BASE_URL = os.environ.get("KLING_BASE_URL", "https://api.piapi.ai/api/v1").rstrip("/")
KLING_VIDEO_PATH = os.environ.get("KLING_VIDEO_PATH", "/text-to-video/kling-3.0-turbo")

PPTX_THEMES = {
    "forest": {
        "dark": (15, 41, 34),
        "light": (244, 247, 245),
        "card": (255, 255, 255),
        "border": (205, 218, 212),
        "accent": (22, 128, 92),
        "text_dark": (18, 28, 25),
        "text_muted": (92, 108, 102),
    },
    "ocean": {
        "dark": (15, 28, 56),
        "light": (241, 245, 249),
        "card": (255, 255, 255),
        "border": (203, 213, 225),
        "accent": (37, 99, 235),
        "text_dark": (15, 23, 42),
        "text_muted": (100, 116, 139),
    },
    "royal": {
        "dark": (34, 20, 62),
        "light": (247, 245, 252),
        "card": (255, 255, 255),
        "border": (218, 212, 236),
        "accent": (124, 58, 237),
        "text_dark": (24, 18, 38),
        "text_muted": (108, 98, 132),
    },
}


def today_str():
    return datetime.date.today().isoformat()


def get_client_ip(req):
    xff = (req.headers.get("X-Forwarded-For") or "").strip()
    if xff:
        return xff.split(",")[0].strip()
    return req.remote_addr or "0.0.0.0"


def make_admin_token():
    msg = f"admin1:{ADMIN_PIN}:{app.secret_key}".encode("utf-8")
    return hmac.new(app.secret_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def is_admin_authenticated(req):
    token = (req.cookies.get(ADMIN_COOKIE_NAME) or "").strip()
    if not token:
        return False
    return hmac.compare_digest(token, make_admin_token())


def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            phone TEXT PRIMARY KEY,
            name TEXT,
            text_count INTEGER DEFAULT 0,
            image_count INTEGER DEFAULT 0,
            last_login TEXT,
            is_vip INTEGER DEFAULT 0,
            vip_expires TEXT DEFAULT '',
            daily_date TEXT DEFAULT '',
            daily_used INTEGER DEFAULT 0,
            is_blocked INTEGER DEFAULT 0
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            phone TEXT,
            title TEXT,
            created_at TEXT
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT,
            session_id TEXT DEFAULT 'default',
            role TEXT,
            content TEXT,
            timestamp TEXT
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS subscription_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT,
            name TEXT,
            tracking_note TEXT,
            created_at TEXT,
            status TEXT DEFAULT 'pending'
        )
        """
    )
    conn.commit()
    return conn


def _split_keys(raw_val):
    if not raw_val:
        return []
    parts = re.split(r"[\s,;]+", str(raw_val).strip())
    return [p.strip() for p in parts if p.strip()]


def get_gemini_api_keys():
    keys = []
    for env_name in ("GEMINI_API_KEYS", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        for k in _split_keys(os.environ.get(env_name, "")):
            if k not in keys:
                keys.append(k)
    return keys


def get_image_api_keys():
    keys = []
    for env_name in ("GEMINI_IMAGE_API_KEYS", "GEMINI_IMAGE_API_KEY"):
        for k in _split_keys(os.environ.get(env_name, "")):
            if k not in keys:
                keys.append(k)
    for k in get_gemini_api_keys():
        if k not in keys:
            keys.append(k)
    return keys


def get_kling_api_keys():
    keys = []
    for env_name in ("KLING_API_KEYS", "KLING_API_KEY", "PIAPI_API_KEY"):
        for k in _split_keys(os.environ.get(env_name, "")):
            if k not in keys:
                keys.append(k)
    return keys


_BALE_ACTIVE_CACHE = {"ts": 0.0, "models": []}


def get_bale_style_active_models():
    now = time.time()
    if now - _BALE_ACTIVE_CACHE["ts"] < 300 and _BALE_ACTIVE_CACHE["models"]:
        return _BALE_ACTIVE_CACHE["models"]
    models = [GEMINI_CHAT_MODEL, "gemini-2.5-flash", "gemini-2.0-flash"]
    _BALE_ACTIVE_CACHE["ts"] = now
    _BALE_ACTIVE_CACHE["models"] = models
    return models


def _build_system_instruction(mode="general", custom_prompt="", lang="fa"):
    mode_map = {
        "general": "شما دستیار هوشمند فارسی «آرین» هستید. دقیق، مفید و منظم پاسخ دهید.",
        "coder": "شما برنامه‌نویس ارشد هستید. کد تمیز، استاندارد و قابل اجرا همراه با توضیح کوتاه بنویسید.",
        "teacher": "شما معلمی صبور هستید. مفاهیم را ساده، گام‌به‌گام و با مثال توضیح دهید.",
        "creative": "شما ایده‌پرداز و نویسنده خلاق هستید.",
        "analyst": "شما تحلیل‌گر دقیق هستید. مزایا، معایب، ریسک‌ها و اعداد را بررسی کنید.",
        "concise": "کوتاه، مستقیم و بدون حاشیه پاسخ دهید.",
        "translator": "مترجم حرفه‌ای و روان باشید.",
        "strategist": "مشاور استراتژی و ساختاردهی منظم باشید.",
    }
    lang_map = {
        "fa": "همیشه به زبان فارسی روان و طبیعی پاسخ دهید.",
        "en": "Always respond clearly in English.",
        "bilingual": "پاسخ را هم به فارسی و هم با معادل/خلاصه انگلیسی ارائه دهید.",
    }
    parts = [mode_map.get(mode, mode_map["general"]), lang_map.get(lang, lang_map["fa"])]
    if custom_prompt and custom_prompt.strip():
        parts.append(f"دستور کاربر: {custom_prompt.strip()}")
    return "\n".join(parts)


def get_gemini_model_and_chat(
    history,
    message,
    pil_images=None,
    mode="general",
    temperature=0.7,
    max_tokens=2048,
    custom_prompt="",
    lang="fa",
    model_override=None,
):
    keys = get_gemini_api_keys()
    if not keys:
        return "کلید API جمنای (GEMINI_API_KEY) در محیط سرور تنظیم نشده است."

    sys_inst = _build_system_instruction(mode=mode, custom_prompt=custom_prompt, lang=lang)
    target_model = (model_override or GEMINI_CHAT_MODEL).strip()
    errors = []

    for api_key in keys:
        if genai_new is not None and genai_types is not None:
            try:
                client = genai_new.Client(api_key=api_key)
                contents = []
                for h in (history or [])[-8:]:
                    role = "model" if h.get("role") == "assistant" else "user"
                    txt = " ".join(h.get("parts") or [])
                    if txt:
                        contents.append(genai_types.Content(role=role, parts=[genai_types.Part.from_text(text=txt)]))
                user_parts = []
                if message:
                    user_parts.append(genai_types.Part.from_text(text=message))
                for im in (pil_images or [])[:4]:
                    buf = io.BytesIO()
                    im.save(buf, format="JPEG", quality=88)
                    user_parts.append(genai_types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"))
                if user_parts:
                    contents.append(genai_types.Content(role="user", parts=user_parts))

                cfg = genai_types.GenerateContentConfig(
                    system_instruction=sys_inst,
                    temperature=float(temperature),
                    max_output_tokens=int(max_tokens),
                )
                resp = client.models.generate_content(model=target_model, contents=contents, config=cfg)
                txt = (getattr(resp, "text", None) or "").strip()
                if txt:
                    return txt
            except Exception as e:
                errors.append(str(e))

        if genai_legacy is not None:
            try:
                genai_legacy.configure(api_key=api_key)
                model = genai_legacy.GenerativeModel(target_model, system_instruction=sys_inst)
                payload = []
                if message:
                    payload.append(message)
                payload.extend((pil_images or [])[:4])
                resp = model.generate_content(
                    payload,
                    generation_config={"temperature": float(temperature), "max_output_tokens": int(max_tokens)},
                )
                txt = (getattr(resp, "text", None) or "").strip()
                if txt:
                    return txt
            except Exception as e:
                errors.append(str(e))

    return f"خطا در ارتباط با Gemini: {' | '.join(errors[-2:]) if errors else 'پاسخی دریافت نشد.'}"


def call_gemini_chat_by_engine(
    engine,
    history,
    message,
    pil_images=None,
    mode="general",
    temperature=0.7,
    max_tokens=2048,
    custom_prompt="",
    lang="fa",
):
    if engine == "bale_auto":
        for m in get_bale_style_active_models():
            res = get_gemini_model_and_chat(
                history,
                message,
                pil_images=pil_images,
                mode=mode,
                temperature=temperature,
                max_tokens=max_tokens,
                custom_prompt=custom_prompt,
                lang=lang,
                model_override=m,
            )
            if res and not res.startswith("خطا در ارتباط با Gemini"):
                return res
        return res
    return get_gemini_model_and_chat(
        history,
        message,
        pil_images=pil_images,
        mode=mode,
        temperature=temperature,
        max_tokens=max_tokens,
        custom_prompt=custom_prompt,
        lang=lang,
        model_override=GEMINI_CHAT_MODEL,
    )


def generate_images_with_gemini(prompt, count=1, aspect_ratio="1:1", image_size="1K"):
    keys = get_image_api_keys()
    if not keys:
        return [], GEMINI_IMAGE_MODEL, "کلید API تصویر تنظیم نشده است."

    urls = []
    errors = []
    for _ in range(max(1, min(2, int(count or 1)))):
        done = False
        for api_key in keys:
            if genai_new is not None and genai_types is not None:
                try:
                    client = genai_new.Client(api_key=api_key)
                    cfg = genai_types.GenerateContentConfig(
                        response_modalities=["IMAGE", "TEXT"],
                        image_config=genai_types.ImageConfig(aspect_ratio=aspect_ratio, image_size=image_size),
                    )
                    resp = client.models.generate_content(model=GEMINI_IMAGE_MODEL, contents=[prompt], config=cfg)
                    for cand in getattr(resp, "candidates", None) or []:
                        content = getattr(cand, "content", None)
                        for part in getattr(content, "parts", None) or []:
                            inline = getattr(part, "inline_data", None)
                            if inline and getattr(inline, "data", None):
                                mime = getattr(inline, "mime_type", None) or "image/png"
                                raw = inline.data
                                if isinstance(raw, bytes):
                                    b64 = base64.b64encode(raw).decode("ascii")
                                else:
                                    b64 = str(raw)
                                urls.append(f"data:{mime};base64,{b64}")
                                done = True
                                break
                        if done:
                            break
                    if done:
                        break
                except Exception as e:
                    errors.append(str(e))
        if not done and errors:
            break
    return urls, GEMINI_IMAGE_MODEL, " | ".join(errors[-2:]) if errors else ""


def create_kling_video_task(prompt, duration=5, aspect_ratio="16:9"):
    keys = get_kling_api_keys()
    if not keys:
        return None, "کلید KLING_API_KEY تنظیم نشده است."
    url = f"{KLING_BASE_URL}{KLING_VIDEO_PATH}"
    body = json.dumps({"prompt": prompt, "duration": int(duration), "aspect_ratio": aspect_ratio}).encode("utf-8")
    last_err = ""
    for k in keys:
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "x-api-key": k, "Authorization": f"Bearer {k}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw), None
        except Exception as e:
            last_err = str(e)
    return None, last_err or "خطا در ارتباط با Kling"


def _extract_json_object(raw_text):
    txt = (raw_text or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", txt)
        txt = re.sub(r"\s*```$", "", txt)
    start = txt.find("{")
    end = txt.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(txt[start : end + 1])
    return json.loads(txt)


def _pptx_set_rtl(paragraph, align=PP_ALIGN.RIGHT):
    paragraph.alignment = align
    pPr = paragraph._p.get_or_add_pPr()
    pPr.set("rtl", "1")


def _pptx_style_run(run, size=14, bold=False, color=(20, 20, 20)):
    run.font.name = "Tahoma"
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(*color)


def _pptx_add_rect(slide, left, top, width, height, fill_rgb, border_rgb=None, rounded=False):
    shape_type = 5 if rounded else 1
    shp = slide.shapes.add_shape(shape_type, left, top, width, height)
    shp.fill.solid()
    shp.fill.fore_color.rgb = RGBColor(*fill_rgb)
    if border_rgb:
        shp.line.color.rgb = RGBColor(*border_rgb)
        shp.line.width = Pt(1)
    else:
        shp.line.fill.background()
    return shp


def _pptx_add_textbox(slide, left, top, width, height, text, size=14, bold=False, color=(20, 20, 20), align=PP_ALIGN.RIGHT):
    tb = slide.shapes.add_textbox(left, top, width, height)
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = str(text or "")
    _pptx_set_rtl(p, align)
    for run in p.runs:
        _pptx_style_run(run, size=size, bold=bold, color=color)
    return tb


def _pptx_add_header(slide, section, title, theme):
    _pptx_add_rect(slide, Inches(0), Inches(0), Inches(13.333), Inches(0.12), theme["accent"])
    if section:
        _pptx_add_textbox(slide, Inches(0.8), Inches(0.32), Inches(11.73), Inches(0.35), section, size=12, bold=True, color=theme["accent"])
    _pptx_add_textbox(slide, Inches(0.8), Inches(0.72), Inches(11.73), Inches(0.8), title, size=26, bold=True, color=theme["text_dark"])
    _pptx_add_rect(slide, Inches(0.8), Inches(1.58), Inches(11.73), Inches(0.03), theme["border"])


def _pptx_add_footer(slide, idx, total, footer_text, theme):
    _pptx_add_rect(slide, Inches(0.8), Inches(6.88), Inches(11.73), Inches(0.02), theme["border"])
    _pptx_add_textbox(slide, Inches(0.8), Inches(6.95), Inches(8.0), Inches(0.35), footer_text, size=11, color=theme["text_muted"])
    _pptx_add_textbox(slide, Inches(9.5), Inches(6.95), Inches(3.03), Inches(0.35), f"{idx} / {total}", size=11, bold=True, color=theme["text_muted"], align=PP_ALIGN.LEFT)


def _fallback_bars_from_bullets(bullets, idx):
    labels = ["اولویت اول", "اولویت دوم", "اولویت سوم", "اولویت چهارم"]
    bars = []
    for i, b in enumerate((bullets or [])[:4]):
        if isinstance(b, dict):
            lbl = (b.get("head") or b.get("text") or labels[i])[:32]
            note = (b.get("text") or "")[:65]
        else:
            txt = str(b)
            lbl = (txt.split(":", 1)[0] if ":" in txt else txt)[:32]
            note = txt[:65]
        pct = max(35, min(95, 88 - i * 12 + ((idx * 5) % 10)))
        bars.append({"label": lbl or labels[i], "percent": pct, "note": note})
    return bars


def _fallback_table_from_bullets(bullets, title):
    headers = ["محور", "توضیح کلیدی", "وضعیت"]
    rows = []
    for i, b in enumerate((bullets or [])[:4], start=1):
        if isinstance(b, dict):
            h = (b.get("head") or f"مورد {i}")[:28]
            t = (b.get("text") or "-")[:70]
        else:
            txt = str(b)
            if ":" in txt:
                h, t = txt.split(":", 1)
                h, t = h.strip()[:28], t.strip()[:70]
            else:
                h, t = f"مورد {i}", txt[:70]
        rows.append([h, t, "مهم"])
    if not rows:
        rows = [[title[:28] or "موضوع", "نقطه کلیدی ارائه", "فعال"]]
    return headers, rows


def normalize_deck_slides(deck_data, target_count=10, title="ارائه هوش مصنوعی آرین"):
    raw_slides = list((deck_data or {}).get("slides") or [])
    cleaned = []

    for i, s in enumerate(raw_slides):
        if not isinstance(s, dict):
            continue
        layout = (s.get("layout") or ("cover" if i == 0 else "bullets")).lower().strip()
        item = {
            "layout": layout,
            "kicker": str(s.get("kicker") or "").strip(),
            "section": str(s.get("section") or f"بخش {(i // 5) + 1}").strip(),
            "title": str(s.get("title") or title).strip(),
            "subtitle": str(s.get("subtitle") or "").strip(),
            "bullets": s.get("bullets") if isinstance(s.get("bullets"), list) else [],
            "bars": s.get("bars") if isinstance(s.get("bars"), list) else [],
            "headers": s.get("headers") if isinstance(s.get("headers"), list) else [],
            "rows": s.get("rows") if isinstance(s.get("rows"), list) else [],
        }
        cleaned.append(item)

    if not cleaned:
        cleaned = [{"layout": "cover", "kicker": "هوش مصنوعی آرین", "title": title, "subtitle": "ارائه جامع"}]
    else:
        cleaned[0]["layout"] = "cover"
        cleaned[0]["title"] = cleaned[0]["title"] or title

    while len(cleaned) < target_count:
        n = len(cleaned) + 1
        sec_num = ((n - 1) // 6) + 1
        if n % 6 == 0:
            cleaned.append({"layout": "section", "section": f"بخش {sec_num}", "title": f"ادامه بررسی {title}"})
        elif n % 3 == 0:
            cleaned.append({
                "layout": "table",
                "section": f"بخش {sec_num}",
                "title": f"جدول جمع‌بندی {n}",
                "headers": ["شاخص", "شرح", "اولویت"],
                "rows": [
                    ["معیار ۱", "نقطه کلیدی و اجرایی", "بالا"],
                    ["معیار ۲", "چالش و راهکار پیشنهادی", "متوسط"],
                    ["معیار ۳", "نتیجه قابل اندازه‌گیری", "کلیدی"],
                ],
            })
        elif n % 2 == 0:
            cleaned.append({
                "layout": "bars",
                "section": f"بخش {sec_num}",
                "title": f"تحلیل درصدی {n}",
                "bars": [
                    {"label": "تاثیر مستقیم", "percent": 82, "note": "بیشترین بازده"},
                    {"label": "سهولت اجرا", "percent": 68, "note": "قابل پیاده‌سازی"},
                    {"label": "پایداری بلندمدت", "percent": 75, "note": "نیاز به پایش"},
                ],
            })
        else:
            cleaned.append({
                "layout": "bullets",
                "section": f"بخش {sec_num}",
                "title": f"نکات کلیدی اسلاید {n}",
                "bullets": [
                    {"head": "مفهوم پایه", "text": f"بررسی تخصصی «{title}» در این مرحله."},
                    {"head": "کاربرد عملی", "text": "نمونه واقعی و قابل استفاده در پروژه."},
                    {"head": "نکته مهم", "text": "پیشگیری از خطاهای رایج و دوباره‌کاری."},
                    {"head": "گام بعدی", "text": "آماده‌سازی برای مرحله بعد."},
                ],
            })

    cleaned = cleaned[:target_count]

    content_table_streak = 0
    for idx, s in enumerate(cleaned):
        if idx == 0:
            continue
        layout = s["layout"]
        if layout == "section":
            content_table_streak = 0
            continue

        if layout == "table":
            if content_table_streak >= 2 or not s["rows"]:
                s["layout"] = "bars" if (idx % 2 == 0) else "bullets"
                if s["layout"] == "bars" and not s["bars"]:
                    s["bars"] = _fallback_bars_from_bullets(s["bullets"], idx)
            else:
                content_table_streak = 0
                continue
        else:
            content_table_streak += 1

        if content_table_streak >= 3 and idx < len(cleaned) - 1:
            s["layout"] = "table"
            if not s["rows"]:
                headers, rows = _fallback_table_from_bullets(s["bullets"], s["title"])
                s["headers"], s["rows"] = headers, rows
            content_table_streak = 0
        elif s["layout"] == "bars" and not s["bars"]:
            s["bars"] = _fallback_bars_from_bullets(s["bullets"], idx)

    deck_data["slides"] = cleaned
    return deck_data


def build_rich_pptx(deck_data, out_buf, theme_name="forest"):
    theme = PPTX_THEMES.get(theme_name, PPTX_THEMES["forest"])
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    footer_text = (deck_data or {}).get("title") or "ارائه تهیه‌شده توسط هوش مصنوعی آرین"
    raw_slides = (deck_data or {}).get("slides") or []
    target_n = max(1, min(30, len(raw_slides) or 1))
    normalized = normalize_deck_slides({"title": footer_text, "slides": raw_slides}, target_count=target_n, title=footer_text)
    slides = normalized["slides"]
    total = len(slides)

    for idx, s in enumerate(slides, start=1):
        layout = (s.get("layout") or ("cover" if idx == 1 else "bullets")).lower()
        slide = prs.slides.add_slide(blank)

        if layout == "cover":
            _pptx_add_rect(slide, 0, 0, prs.slide_width, prs.slide_height, theme["dark"])
            _pptx_add_rect(slide, Inches(0), Inches(7.2), prs.slide_width, Inches(0.3), theme["accent"])
            if s.get("kicker"):
                _pptx_add_textbox(slide, Inches(1.0), Inches(1.7), Inches(11.3), Inches(0.5), s["kicker"], size=16, bold=True, color=theme["accent"])
            _pptx_add_textbox(slide, Inches(1.0), Inches(2.3), Inches(11.3), Inches(1.8), s.get("title") or footer_text, size=44, bold=True, color=(255, 255, 255))
            if s.get("subtitle"):
                _pptx_add_textbox(slide, Inches(1.0), Inches(4.3), Inches(11.3), Inches(1.2), s["subtitle"], size=20, color=(218, 224, 221))
            continue

        if layout == "section":
            _pptx_add_rect(slide, 0, 0, prs.slide_width, prs.slide_height, theme["dark"])
            _pptx_add_rect(slide, Inches(12.2), Inches(2.6), Inches(0.25), Inches(2.3), theme["accent"])
            if s.get("section"):
                _pptx_add_textbox(slide, Inches(1.0), Inches(2.7), Inches(10.9), Inches(0.6), s["section"], size=18, bold=True, color=theme["accent"])
            _pptx_add_textbox(slide, Inches(1.0), Inches(3.35), Inches(10.9), Inches(1.6), s.get("title") or "", size=38, bold=True, color=(255, 255, 255))
            continue

        _pptx_add_rect(slide, 0, 0, prs.slide_width, prs.slide_height, theme["light"])
        _pptx_add_header(slide, s.get("section", ""), s.get("title", ""), theme)

        if layout == "bars":
            bars = (s.get("bars") or [])[:5]
            y = 1.95
            bar_w = 10.6
            for item in bars:
                pct = max(0, min(100, int(item.get("percent") or 0)))
                label = item.get("label") or ""
                note = item.get("note") or ""
                _pptx_add_textbox(slide, Inches(2.0), Inches(y), Inches(10.5), Inches(0.4), label, size=17, bold=True, color=theme["text_dark"])
                _pptx_add_textbox(slide, Inches(0.8), Inches(y), Inches(1.1), Inches(0.4), f"{pct}%", size=18, bold=True, color=theme["accent"], align=PP_ALIGN.LEFT)
                _pptx_add_rect(slide, Inches(1.9), Inches(y + 0.48), Inches(bar_w), Inches(0.32), theme["border"], rounded=True)
                fill_w = bar_w * (pct / 100.0)
                if fill_w > 0.1:
                    _pptx_add_rect(slide, Inches(1.9 + (bar_w - fill_w)), Inches(y + 0.48), Inches(fill_w), Inches(0.32), theme["accent"], rounded=True)
                if note:
                    _pptx_add_textbox(slide, Inches(1.9), Inches(y + 0.85), Inches(bar_w), Inches(0.35), note, size=12, color=theme["text_muted"])
                y += 1.25 if note else 1.05

        elif layout == "table" and s.get("rows"):
            headers = s.get("headers") or []
            rows = s.get("rows") or []
            col_count = max(len(headers), max((len(r) for r in rows), default=0))
            if col_count > 0:
                total_rows = (1 if headers else 0) + len(rows[:7])
                tbl_shape = slide.shapes.add_table(total_rows, col_count, Inches(0.8), Inches(1.85), Inches(11.73), Inches(4.7))
                tbl = tbl_shape.table
                r_offset = 0
                if headers:
                    for c_i, h in enumerate(headers[:col_count]):
                        cell = tbl.cell(0, col_count - 1 - c_i)
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = RGBColor(*theme["dark"])
                        p = cell.text_frame.paragraphs[0]
                        p.text = str(h)
                        _pptx_set_rtl(p, PP_ALIGN.RIGHT)
                        for run in p.runs:
                            _pptx_style_run(run, size=14, bold=True, color=(255, 255, 255))
                    r_offset = 1
                for r_i, row in enumerate(rows[:7]):
                    bg = theme["card"] if r_i % 2 == 0 else theme["light"]
                    for c_i, val in enumerate(row[:col_count]):
                        cell = tbl.cell(r_i + r_offset, col_count - 1 - c_i)
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = RGBColor(*bg)
                        p = cell.text_frame.paragraphs[0]
                        p.text = str(val)
                        _pptx_set_rtl(p, PP_ALIGN.RIGHT)
                        for run in p.runs:
                            _pptx_style_run(run, size=13, bold=(c_i == 0), color=theme["text_dark"])
        else:
            bullets = (s.get("bullets") or [])[:6]
            n = max(1, len(bullets))
            cols = 2 if n >= 4 else 1
            rows_cnt = (n + cols - 1) // cols
            gap = 0.28
            card_w = (11.73 - gap * (cols - 1)) / cols
            card_h = min(1.55, (4.85 - gap * (rows_cnt - 1)) / rows_cnt)

            for i, b in enumerate(bullets):
                r_idx = i // cols
                c_idx = i % cols
                left = 0.8 + (cols - 1 - c_idx) * (card_w + gap)
                top = 1.85 + r_idx * (card_h + gap)
                _pptx_add_rect(slide, Inches(left), Inches(top), Inches(card_w), Inches(card_h), theme["card"], border_rgb=theme["border"], rounded=True)

                if isinstance(b, dict):
                    head = b.get("head") or ""
                    body = b.get("text") or ""
                else:
                    txt = str(b).strip()
                    if ":" in txt:
                        head, body = txt.split(":", 1)
                    else:
                        head, body = "", txt

                tb = slide.shapes.add_textbox(Inches(left + 0.2), Inches(top + 0.16), Inches(card_w - 0.4), Inches(card_h - 0.28))
                tf = tb.text_frame
                tf.word_wrap = True
                if head.strip():
                    p1 = tf.paragraphs[0]
                    p1.text = head.strip()
                    p1.space_after = Pt(4)
                    _pptx_set_rtl(p1, PP_ALIGN.RIGHT)
                    for run in p1.runs:
                        _pptx_style_run(run, size=16, bold=True, color=theme["accent"])
                    p2 = tf.add_paragraph()
                    p2.text = body.strip()
                    _pptx_set_rtl(p2, PP_ALIGN.RIGHT)
                    for run in p2.runs:
                        _pptx_style_run(run, size=14, color=theme["text_dark"])
                else:
                    p1 = tf.paragraphs[0]
                    p1.text = body.strip()
                    _pptx_set_rtl(p1, PP_ALIGN.RIGHT)
                    for run in p1.runs:
                        _pptx_style_run(run, size=15, color=theme["text_dark"])

        _pptx_add_footer(slide, idx, total, footer_text, theme)

    prs.save(out_buf)
    out_buf.seek(0)


def generate_deck_in_batches(topic, total_slides, source_content=""):
    total_slides = max(5, min(30, int(total_slides or 10)))
    all_slides = []
    batch_size = 10
    start_idx = 1

    while start_idx <= total_slides:
        end_idx = min(total_slides, start_idx + batch_size - 1)
        count_here = end_idx - start_idx + 1
        is_first = (start_idx == 1)

        context_block = f"\nمتن مرجع:\n{str(source_content)[:4000]}\n" if source_content else ""
        prompt = f"""
یک بخش از ارائه حرفه‌ای فارسی درباره «{topic}» بساز؛ دقیقاً {count_here} اسلاید (از اسلاید {start_idx} تا {end_idx} از کل {total_slides} اسلاید).
{context_block}
قوانین حیاتی:
- فقط JSON معتبر برگردان (بدون توضیح اضافه).
- اکثر اسلایدها باید bullets (کارت‌ها) یا bars (نمودار درصدی) یا section باشند.
- قانون جدول: فقط از هر ۳ اسلاید دقیقاً ۱ اسلاید layout="table" داشته باشد؛ بقیه جدول نباشند!
- {"اسلاید اول حتماً cover باشد." if is_first else "در این بخش cover نساز."}

ساختار:
{{
  "title": "{topic}",
  "slides": [
    {{"layout": "bullets", "section": "بخش ۱", "title": "عنوان", "bullets": [{{"head": "تیتر", "text": "توضیح"}}]}},
    {{"layout": "bars", "section": "بخش ۱", "title": "نمودار", "bars": [{{"label": "مورد", "percent": 75, "note": "توضیح"}}]}},
    {{"layout": "table", "section": "بخش ۱", "title": "جدول", "headers": ["ستون ۱", "ستون ۲"], "rows": [["داده ۱", "داده ۲"]]}}
  ]
}}
"""
        raw = get_gemini_model_and_chat([], prompt, mode="strategist", temperature=0.55, max_tokens=4096, lang="fa")
        try:
            parsed = _extract_json_object(raw)
            batch_slides = parsed.get("slides") if isinstance(parsed, dict) else []
            if isinstance(batch_slides, list):
                all_slides.extend(batch_slides[:count_here])
        except Exception:
            pass

        if len(all_slides) < end_idx:
            missing = end_idx - len(all_slides)
            for _ in range(missing):
                num = len(all_slides) + 1
                all_slides.append({
                    "layout": "table" if (num % 3 == 0) else ("bars" if num % 2 == 0 else "bullets"),
                    "section": f"بخش {((num - 1) // 6) + 1}",
                    "title": f"{topic} — اسلاید {num}",
                    "bullets": [{"head": "نکته کلیدی", "text": f"ادامه بررسی موضوع {topic}"}],
                })
        start_idx = end_idx + 1

    deck = {"title": topic, "slides": all_slides[:total_slides]}
    return normalize_deck_slides(deck, target_count=total_slides, title=topic)


def get_user_quota_info(cursor, phone, name="کاربر"):
    now_date = today_str()
    now_ts = str(datetime.datetime.now())
    cursor.execute(
        "SELECT name, text_count, image_count, is_vip, vip_expires, daily_date, daily_used, is_blocked FROM users WHERE phone = ?",
        (phone,),
    )
    row = cursor.fetchone()
    if not row:
        cursor.execute(
            """
            INSERT INTO users (phone, name, text_count, image_count, last_login, is_vip, vip_expires, daily_date, daily_used, is_blocked)
            VALUES (?, ?, 0, 0, ?, 0, '', ?, 0, 0)
            """,
            (phone, name, now_ts, now_date),
        )
        text_count = image_count = is_vip = daily_used = is_blocked = 0
        vip_expires = ""
    else:
        db_name, text_count, image_count, is_vip, vip_expires, daily_date, daily_used, is_blocked = row
        if name and name != "کاربر" and name != db_name:
            cursor.execute("UPDATE users SET name = ?, last_login = ? WHERE phone = ?", (name, now_ts, phone))
        else:
            cursor.execute("UPDATE users SET last_login = ? WHERE phone = ?", (now_ts, phone))
        text_count = text_count or 0
        image_count = image_count or 0
        is_vip = int(is_vip or 0)
        vip_expires = vip_expires or ""
        daily_used = int(daily_used or 0)
        is_blocked = int(is_blocked or 0)
        if is_vip == 1 and vip_expires:
            try:
                if datetime.date.today() > datetime.date.fromisoformat(vip_expires):
                    is_vip = 0
                    vip_expires = ""
                    cursor.execute("UPDATE users SET is_vip = 0, vip_expires = '' WHERE phone = ?", (phone,))
            except Exception:
                pass
        if daily_date != now_date:
            daily_used = 0
            cursor.execute("UPDATE users SET daily_date = ?, daily_used = 0 WHERE phone = ?", (now_date, phone))

    daily_limit = VIP_DAILY_LIMIT if is_vip == 1 else FREE_DAILY_LIMIT
    remaining = 0 if is_blocked == 1 else max(0, daily_limit - daily_used)
    return {
        "name": name,
        "text_count": text_count,
        "image_count": image_count,
        "is_vip": is_vip == 1,
        "plan_label": "دارای اشتراک" if is_vip == 1 else "طرح رایگان",
        "vip_expires": vip_expires,
        "daily_limit": daily_limit,
        "daily_used": daily_used,
        "remaining": remaining,
        "is_blocked": is_blocked == 1,
        "price": SUBSCRIPTION_PRICE,
        "card_number": CARD_NUMBER,
        "rubika_id": RUBIKA_ID,
    }
    LOGIN_PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
__GOOGLE_META__
<title>هوش مصنوعی آرین | چت، تصویر و ویدیو Kling 3.0 Turbo</title>
<meta name="description" content="سامانه هوش مصنوعی آرین برای چت هوشمند فارسی، تولید تصویر و ساخت ویدیو با Kling 3.0 Turbo.">
<meta name="robots" content="index, follow">
<style>
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; font-family: Tahoma, 'Segoe UI', sans-serif; }
body {
  background: radial-gradient(circle at top right, rgba(99,102,241,0.22), transparent 45%),
              radial-gradient(circle at bottom left, rgba(16,185,129,0.14), transparent 45%),
              #070b14;
  color: #f8fafc; min-height: 100vh; display: flex; justify-content: center; align-items: center; padding: 16px;
}
.box {
  background: rgba(21, 30, 50, 0.92); backdrop-filter: blur(14px);
  border: 1px solid rgba(148, 163, 184, 0.18); border-radius: 24px;
  padding: 34px 26px; width: 100%; max-width: 430px; text-align: center;
  box-shadow: 0 24px 60px rgba(0,0,0,0.55);
}
.pill { display: inline-block; background: rgba(99,102,241,0.18); border: 1px solid rgba(129,140,248,0.35); color: #c7d2fe; padding: 4px 12px; border-radius: 999px; font-size: 11.5px; margin-bottom: 12px; }
h1 { font-size: 22px; margin-bottom: 8px; }
p { color: #94a3b8; font-size: 13px; margin-bottom: 20px; line-height: 1.75; }
input { width: 100%; padding: 13px 14px; margin-bottom: 11px; background: #0c1220; border: 1px solid #25324b; border-radius: 13px; color: #f8fafc; font-size: 14px; outline: none; transition: 0.2s; }
input:focus { border-color: #6366f1; box-shadow: 0 0 0 3px rgba(99,102,241,0.2); }
button { width: 100%; padding: 13.5px; margin-top: 6px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: #fff; border: none; border-radius: 13px; font-size: 15px; font-weight: bold; cursor: pointer; }
button:hover { filter: brightness(1.08); }
.features { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 18px; }
.feat { background: rgba(13,19,34,0.8); border: 1px solid #1e293b; border-radius: 12px; padding: 9px 6px; font-size: 11px; color: #cbd5e1; }
.note { margin-top: 14px; font-size: 12px; color: #94a3b8; line-height: 1.7; }
</style>
</head>
<body>
<div class="box">
<div class="pill">نسخه پرو • Gemini 3.1 Flash Lite &amp; Kling 3.0 Turbo</div>
<h1>هوش مصنوعی آرین</h1>
<p>دستیار هوشمند فارسی با قابلیت مقایسه چند تصویر، کدنویسی، استودیوی تصویر Gemini، خروجی فایل و ساخت ویدیو با Kling 3.0 Turbo</p>
<form action="/do-login" method="POST">
<input type="text" name="name" placeholder="نام و نام خانوادگی" required>
<input type="text" name="phone" placeholder="شماره تلفن (مثلا 09123456789)" required>
<button type="submit">ورود به سامانه هوش مصنوعی</button>
</form>
<div class="features">
<div class="feat">رایگان: ۵/روز</div>
<div class="feat">اشتراک: ۱۰/روز</div>
<div class="feat">Word/Excel/PPT/PDF</div>
</div>
<div class="note">با فعال‌سازی اشتراک ماهانه ۴۰۰,۰۰۰ تومان، وضعیت شما بلافاصله به «دارای اشتراک (۱۰/۱۰)» تغییر می‌کند.</div>
</div>
</body>
</html>"""


ADMIN_LOCK_PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="robots" content="noindex, nofollow">
<title>ورود به پنل مدیریت</title>
<style>
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; font-family: Tahoma, sans-serif; }
body { background: #070b14; color: #f8fafc; min-height: 100vh; display: flex; justify-content: center; align-items: center; padding: 16px; }
.card { background: #131c30; border: 1px solid #26334d; border-radius: 20px; padding: 30px 24px; width: 100%; max-width: 380px; text-align: center; box-shadow: 0 20px 50px rgba(0,0,0,0.5); }
h1 { font-size: 19px; margin-bottom: 8px; }
p { color: #94a3b8; font-size: 12.5px; margin-bottom: 18px; line-height: 1.7; }
input { width: 100%; padding: 12px 14px; background: #0b111e; border: 1px solid #26334d; border-radius: 12px; color: #fff; font-size: 14px; margin-bottom: 12px; outline: none; text-align: center; letter-spacing: 3px; }
input:focus { border-color: #6366f1; }
button { width: 100%; padding: 12px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: #fff; border: none; border-radius: 12px; font-weight: bold; font-size: 14px; cursor: pointer; }
.err { color: #f87171; font-size: 12.5px; margin-top: 10px; min-height: 18px; }
</style>
</head>
<body>
<div class="card">
<h1>احراز هویت پنل مدیریت</h1>
<p>برای ورود به پنل مدیریت اشتراک (<code>/admin1</code>)، رمز عبور را وارد کنید.</p>
<input type="password" id="pin-input" placeholder="رمز عبور" autofocus>
<button type="button" id="btn-unlock">ورود به پنل</button>
<div class="err" id="err-msg">__ERR_MSG__</div>
</div>
<script>
(function() {
  function submitPin() {
    var pin = String(document.getElementById("pin-input").value || "").trim();
    var err = document.getElementById("err-msg");
    if (!pin) { err.textContent = "رمز عبور را وارد کنید."; return; }
    fetch("/admin1/auth", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin: pin })
    })
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (d && d.status === "success") {
        window.location.href = "/admin1";
      } else {
        err.textContent = (d && d.message) || "رمز اشتباه است.";
      }
    })
    .catch(function() { err.textContent = "خطا در ارتباط با سرور."; });
  }
  document.getElementById("btn-unlock").addEventListener("click", submitPin);
  document.getElementById("pin-input").addEventListener("keydown", function(e) {
    if (e.key === "Enter") submitPin();
  });
})();
</script>
</body>
</html>"""


ADMIN_PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="robots" content="noindex, nofollow">
<title>پنل مدیریت اشتراک آرین (admin1)</title>
<style>
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; font-family: Tahoma, sans-serif; }
body { background: #070b14; color: #f8fafc; min-height: 100vh; padding: 20px; }
.wrap { max-width: 1120px; margin: 0 auto; }
.card { background: #131c30; border: 1px solid #23304a; border-radius: 18px; padding: 18px; margin-bottom: 16px; }
h1 { font-size: 20px; margin-bottom: 5px; }
h2 { font-size: 15.5px; margin-bottom: 12px; }
p.sub { color: #94a3b8; font-size: 12.5px; }
.kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; margin-bottom: 16px; }
.kpi { background: #131c30; border: 1px solid #23304a; border-radius: 14px; padding: 14px; }
.kpi span { color: #94a3b8; font-size: 12px; display: block; }
.kpi strong { font-size: 20px; margin-top: 4px; display: block; color: #c7d2fe; }
.row { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
input, select { padding: 10px 12px; background: #0b111e; border: 1px solid #23304a; border-radius: 10px; color: #f8fafc; font-size: 13px; outline: none; }
button { padding: 9px 13px; border: none; border-radius: 10px; font-weight: bold; font-size: 12px; cursor: pointer; color: #fff; background: #6366f1; }
button.green { background: #10b981; }
button.red { background: #ef4444; }
button.amber { background: #d97706; }
button.gray { background: #334155; }
table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }
th, td { border-bottom: 1px solid #23304a; padding: 10px 8px; text-align: right; }
th { color: #94a3b8; font-weight: bold; }
.badge-vip { background: rgba(16, 185, 129, 0.2); color: #34d399; padding: 3px 8px; border-radius: 8px; }
.badge-free { background: rgba(148, 163, 184, 0.2); color: #cbd5e1; padding: 3px 8px; border-radius: 8px; }
.badge-blk { background: rgba(239, 68, 68, 0.2); color: #f87171; padding: 3px 8px; border-radius: 8px; }
.msg { margin-top: 10px; font-size: 13px; color: #34d399; }
.act-group { display: flex; gap: 5px; flex-wrap: wrap; }
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
      <div>
        <h1>پنل مدیریت و ارتقای اشتراک آرین</h1>
        <p class="sub">فعال‌سازی اشتراک ماهانه ۴۰۰,۰۰۰ تومان (۱۰/۱۰ پیام در روز) پس از تایید رسید در روبیکا</p>
      </div>
      <div class="row">
        <button type="button" class="gray" id="btn-load">بروزرسانی</button>
        <button type="button" class="red" id="btn-lock">خروج از پنل</button>
        <a href="/app" style="color:#93c5fd;font-size:13px;text-decoration:none;">بازگشت به اپ</a>
      </div>
    </div>
  </div>

  <div class="kpi-grid">
    <div class="kpi"><span>کل کاربران</span><strong id="kpi-users">0</strong></div>
    <div class="kpi"><span>کاربران دارای اشتراک</span><strong id="kpi-vip">0</strong></div>
    <div class="kpi"><span>درخواست‌های در انتظار</span><strong id="kpi-pending">0</strong></div>
    <div class="kpi"><span>کاربران مسدود</span><strong id="kpi-blocked">0</strong></div>
  </div>

  <div class="card">
    <h2>ارتقا یا تغییر سریع وضعیت کاربر</h2>
    <div class="row">
      <input type="text" id="target-phone" placeholder="شماره تلفن کاربر (مثلا 09185599183)">
      <input type="text" id="target-name" placeholder="نام کاربر (اختیاری)">
      <input type="number" id="target-days" value="30" min="1" max="365" style="width:95px;">
      <button type="button" class="green" id="btn-grant-vip">فعال‌سازی اشتراک (۱۰/۱۰)</button>
      <button type="button" class="red" id="btn-revoke-vip">تبدیل به رایگان (۵/۵)</button>
    </div>
    <div class="msg" id="admin-msg"></div>
  </div>

  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:8px;">
      <h2 style="margin:0;">لیست کاربران</h2>
      <div class="row">
        <input type="text" id="user-filter" placeholder="جستجو با شماره یا نام...">
        <select id="user-status-filter">
          <option value="all">همه وضعیت‌ها</option>
          <option value="vip">دارای اشتراک</option>
          <option value="free">طرح رایگان</option>
          <option value="blocked">مسدود</option>
        </select>
      </div>
    </div>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>شماره تلفن</th>
            <th>نام</th>
            <th>وضعیت</th>
            <th>انقضا</th>
            <th>سهمیه امروز</th>
            <th>کل پیام‌ها</th>
            <th>عملیات</th>
          </tr>
        </thead>
        <tbody id="users-tbody"></tbody>
      </table>
    </div>
  </div>

  <div class="card">
    <h2>درخواست‌های خرید اشتراک</h2>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>شناسه</th>
            <th>شماره تلفن</th>
            <th>نام</th>
            <th>توضیح</th>
            <th>زمان</th>
            <th>وضعیت</th>
            <th>عملیات</th>
          </tr>
        </thead>
        <tbody id="reqs-tbody"></tbody>
      </table>
    </div>
  </div>
</div>

<script>
(function() {
  var allUsers = [];
  function byId(id) { return document.getElementById(id); }
  function showAdminMsg(text, isErr) {
    var el = byId("admin-msg");
    el.style.color = isErr ? "#f87171" : "#34d399";
    el.textContent = text;
  }
  function callAdmin(url, payload, onOk) {
    fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {})
    })
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (!d || d.status !== "success") {
        showAdminMsg((d && d.message) || "خطا در انجام عملیات", true);
        return;
      }
      if (onOk) onOk(d);
    })
    .catch(function() { showAdminMsg("خطا در ارتباط با سرور", true); });
  }

  function renderUsers() {
    var q = String((byId("user-filter") || {}).value || "").trim().toLowerCase();
    var st = String((byId("user-status-filter") || {}).value || "all");
    var ut = byId("users-tbody");
    ut.innerHTML = "";
    allUsers.forEach(function(u) {
      var matchQ = !q || String(u.phone).toLowerCase().indexOf(q) !== -1 || String(u.name).toLowerCase().indexOf(q) !== -1;
      var matchSt = st === "all"
        || (st === "blocked" && u.is_blocked)
        || (st === "vip" && !u.is_blocked && u.is_vip)
        || (st === "free" && !u.is_blocked && !u.is_vip);
      if (!matchQ || !matchSt) return;

      var tr = document.createElement("tr");
      var lim = u.is_vip ? 10 : 5;
      var rem = u.is_blocked ? 0 : Math.max(0, lim - u.daily_used);
      var badge = u.is_blocked
        ? '<span class="badge-blk">مسدود</span>'
        : (u.is_vip ? '<span class="badge-vip">دارای اشتراک</span>' : '<span class="badge-free">طرح رایگان</span>');
      tr.innerHTML =
        '<td>' + u.phone + '</td><td>' + u.name + '</td><td>' + badge + '</td>' +
        '<td>' + (u.vip_expires || "-") + '</td><td>' + rem + ' از ' + lim + '</td>' +
        '<td>' + u.text_count + '</td><td><div class="act-group"></div></td>';
      var grp = tr.querySelector(".act-group");

      var bVip = document.createElement("button");
      bVip.type = "button"; bVip.className = "green"; bVip.textContent = "اشتراک 30 روزه";
      bVip.addEventListener("click", function() {
        callAdmin("/api/admin/set_vip", { phone: u.phone, name: u.name, is_vip: 1, days: 30, reset_daily: 1 }, function(res) {
          showAdminMsg(res.message, false); loadAll();
        });
      });
      grp.appendChild(bVip);

      if (u.is_vip) {
        var bFree = document.createElement("button");
        bFree.type = "button"; bFree.className = "gray"; bFree.textContent = "رایگان";
        bFree.addEventListener("click", function() {
          callAdmin("/api/admin/set_vip", { phone: u.phone, name: u.name, is_vip: 0, days: 0 }, function(res) {
            showAdminMsg(res.message, false); loadAll();
          });
        });
        grp.appendChild(bFree);
      }

      var bReset = document.createElement("button");
      bReset.type = "button"; bReset.className = "amber"; bReset.textContent = "ریست امروز";
      bReset.addEventListener("click", function() {
        callAdmin("/api/admin/reset_daily", { phone: u.phone }, function(res) {
          showAdminMsg(res.message, false); loadAll();
        });
      });
      grp.appendChild(bReset);

      var bBlk = document.createElement("button");
      bBlk.type = "button"; bBlk.className = "red"; bBlk.textContent = u.is_blocked ? "رفع مسدودیت" : "مسدود";
      bBlk.addEventListener("click", function() {
        callAdmin("/api/admin/toggle_block", { phone: u.phone, block: u.is_blocked ? 0 : 1 }, function(res) {
          showAdminMsg(res.message, false); loadAll();
        });
      });
      grp.appendChild(bBlk);
      ut.appendChild(tr);
    });
  }

  function loadAll() {
    callAdmin("/api/admin/dashboard", {}, function(d) {
      showAdminMsg("اطلاعات بروزرسانی شد", false);
      allUsers = d.users || [];
      var reqs = d.requests || [];
      byId("kpi-users").textContent = String(allUsers.length);
      byId("kpi-vip").textContent = String(allUsers.filter(function(x){return x.is_vip && !x.is_blocked;}).length);
      byId("kpi-blocked").textContent = String(allUsers.filter(function(x){return x.is_blocked;}).length);
      byId("kpi-pending").textContent = String(reqs.filter(function(x){return x.status === "pending";}).length);
      renderUsers();

      var rt = byId("reqs-tbody");
      rt.innerHTML = "";
      reqs.forEach(function(req) {
        var tr = document.createElement("tr");
        tr.innerHTML =
          '<td>' + req.id + '</td><td>' + req.phone + '</td><td>' + req.name + '</td>' +
          '<td>' + (req.tracking_note || "-") + '</td><td>' + req.created_at + '</td>' +
          '<td>' + req.status + '</td><td><div class="act-group"></div></td>';
        var grp = tr.querySelector(".act-group");
        var bOk = document.createElement("button");
        bOk.type = "button"; bOk.className = "green"; bOk.textContent = "تایید (10/10)";
        bOk.addEventListener("click", function() {
          callAdmin("/api/admin/set_vip", { phone: req.phone, name: req.name, is_vip: 1, days: 30, req_id: req.id, reset_daily: 1 }, function(res) {
            showAdminMsg(res.message, false); loadAll();
          });
        });
        var bNo = document.createElement("button");
        bNo.type = "button"; bNo.className = "red"; bNo.textContent = "رد";
        bNo.addEventListener("click", function() {
          callAdmin("/api/admin/reject_request", { req_id: req.id }, function(res) {
            showAdminMsg(res.message, false); loadAll();
          });
        });
        grp.appendChild(bOk); grp.appendChild(bNo);
        rt.appendChild(tr);
      });
    });
  }

  byId("user-filter").addEventListener("input", renderUsers);
  byId("user-status-filter").addEventListener("change", renderUsers);
  byId("btn-load").addEventListener("click", loadAll);
  byId("btn-lock").addEventListener("click", function() {
    fetch("/admin1/logout", { method: "POST" }).then(function() { window.location.href = "/admin1"; });
  });
  byId("btn-grant-vip").addEventListener("click", function() {
    callAdmin("/api/admin/set_vip", {
      phone: String(byId("target-phone").value || "").trim(),
      name: String(byId("target-name").value || "").trim(),
      is_vip: 1,
      days: parseInt(byId("target-days").value || "30", 10) || 30,
      reset_daily: 1
    }, function(res) { showAdminMsg(res.message, false); loadAll(); });
  });
  byId("btn-revoke-vip").addEventListener("click", function() {
    callAdmin("/api/admin/set_vip", {
      phone: String(byId("target-phone").value || "").trim(),
      name: String(byId("target-name").value || "").trim(),
      is_vip: 0,
      days: 0
    }, function(res) { showAdminMsg(res.message, false); loadAll(); });
  });
  loadAll();
})();
</script>
</body>
</html>"""


APP_PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
__GOOGLE_META__
<title>هوش مصنوعی آرین | چت، تصویر و ویدیو Kling 3.0 Turbo</title>
<meta name="description" content="چت هوشمند فارسی، تحلیل چند تصویر، استودیوی تصویر Gemini، خروجی فایل و ساخت ویدیو با Kling 3.0 Turbo.">
<meta name="robots" content="index, follow">
<style>
:root {
  --bg-color: #070b14;
  --sidebar-bg: #0f1626;
  --card-bg: #141e33;
  --input-bg: #0b111f;
  --accent-color: #6366f1;
  --accent-soft: rgba(99, 102, 241, 0.16);
  --text-main: #f8fafc;
  --text-muted: #94a3b8;
  --border-color: #1f2b42;
  --bot-bubble: #121b2e;
}
body.light-theme {
  --bg-color: #f1f5f9;
  --sidebar-bg: #ffffff;
  --card-bg: #ffffff;
  --input-bg: #f8fafc;
  --accent-color: #4f46e5;
  --accent-soft: rgba(79, 70, 229, 0.1);
  --text-main: #0f172a;
  --text-muted: #64748b;
  --border-color: #e2e8f0;
  --bot-bubble: #ffffff;
}
body.compact .msg { padding: 8px 12px; font-size: 13px; }
body.compact .chat-box { gap: 9px; padding: 12px; }
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; font-family: Tahoma, 'Segoe UI', sans-serif; }
body { background-color: var(--bg-color); color: var(--text-main); height: 100vh; display: flex; overflow: hidden; }
aside { width: 308px; background: var(--sidebar-bg); border-left: 1px solid var(--border-color); display: flex; flex-direction: column; padding: 14px 12px; flex-shrink: 0; overflow-y: auto; }
.brand { font-size: 15.5px; font-weight: bold; margin-bottom: 10px; display: flex; align-items: center; gap: 10px; }
.ai-quantum-logo { width: 35px; height: 35px; background: radial-gradient(circle, #3b82f6 0%, #1e1b4b 85%); border-radius: 12px; border: 1.5px solid #a855f7; position: relative; flex-shrink: 0; }
.ai-quantum-logo::after { content: ''; position: absolute; width: 8px; height: 8px; background: #ffffff; border-radius: 50%; top: 50%; left: 50%; transform: translate(-50%, -50%); }
.plan-banner { background: var(--accent-soft); border: 1px solid var(--border-color); border-radius: 13px; padding: 10px 11px; margin-bottom: 10px; font-size: 12px; }
.plan-banner-top { display: flex; justify-content: space-between; align-items: center; font-weight: bold; margin-bottom: 5px; }
.vip-badge { background: #10b981; color: #fff; padding: 2px 8px; border-radius: 8px; font-size: 10.5px; }
.free-badge { background: #6366f1; color: #fff; padding: 2px 8px; border-radius: 8px; font-size: 10.5px; }
.quota-bar { height: 6px; background: rgba(148, 163, 184, 0.25); border-radius: 99px; overflow: hidden; margin-top: 6px; }
.quota-fill { height: 100%; background: linear-gradient(90deg, #6366f1, #10b981); width: 100%; transition: width 0.25s ease; }
.new-chat-btn { width: 100%; padding: 10px 14px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none; border-radius: 12px; font-size: 13px; font-weight: bold; cursor: pointer; margin-bottom: 9px; }
.sessions-list { display: flex; flex-direction: column; gap: 5px; max-height: 112px; overflow-y: auto; margin-bottom: 9px; }
.session-item { padding: 8px 10px; border-radius: 10px; background: var(--input-bg); color: var(--text-muted); font-size: 12px; cursor: pointer; display: flex; justify-content: space-between; align-items: center; gap: 6px; border: 1px solid transparent; }
.session-item.active { border-color: var(--accent-color); color: var(--text-main); background: var(--accent-soft); }
.session-title { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.session-actions { display: flex; gap: 4px; }
.mini-act { background: transparent; border: none; color: var(--text-muted); cursor: pointer; font-size: 11px; padding: 2px 4px; border-radius: 6px; }
.menu-list { list-style: none; display: flex; flex-direction: column; gap: 4px; margin-bottom: 8px; }
.menu-item { padding: 9px 12px; border-radius: 11px; cursor: pointer; display: flex; align-items: center; gap: 9px; color: var(--text-muted); font-size: 12.5px; border: none; background: transparent; width: 100%; text-align: right; text-decoration: none; }
.menu-item:hover { background: var(--accent-soft); color: var(--text-main); }
.menu-item.active { background: var(--accent-color); color: white; font-weight: bold; }
.menu-item.sub-highlight { border: 1px solid rgba(16, 185, 129, 0.45); color: #34d399; }
.menu-divider { height: 1px; background: var(--border-color); margin: 5px 0; }
.option-box { background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; padding: 8px 10px; margin-bottom: 7px; font-size: 12px; color: var(--text-muted); }
.option-box label { display: flex; justify-content: space-between; margin-bottom: 4px; color: var(--text-main); }
.option-box input[type="range"] { width: 100%; accent-color: var(--accent-color); cursor: pointer; }
.option-box select, .option-box textarea { width: 100%; background: var(--sidebar-bg); color: var(--text-main); border: 1px solid var(--border-color); border-radius: 8px; padding: 6px 8px; font-size: 11.5px; outline: none; }
.option-box textarea { resize: vertical; min-height: 42px; max-height: 85px; }
.stats-card { background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; padding: 9px 10px; margin-bottom: 8px; font-size: 12px; color: var(--text-muted); }
.stats-row { display: flex; justify-content: space-between; margin-top: 4px; color: var(--text-main); font-weight: bold; }
main { flex-grow: 1; display: flex; flex-direction: column; height: 100%; background: var(--bg-color); min-width: 0; }
header { padding: 10px 15px; border-bottom: 1px solid var(--border-color); display: flex; justify-content: space-between; align-items: center; gap: 8px; background: var(--sidebar-bg); }
.header-controls { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.search-input { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); padding: 7px 10px; border-radius: 10px; font-size: 12px; outline: none; width: 115px; }
.mode-select { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); padding: 7px 9px; border-radius: 10px; font-size: 12px; outline: none; cursor: pointer; }
.header-icon-btn { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); height: 34px; padding: 0 10px; border-radius: 10px; cursor: pointer; font-size: 12px; }
.header-icon-btn:hover { border-color: var(--accent-color); }
.status-chip { padding: 6px 11px; border-radius: 20px; font-size: 12px; font-weight: bold; border: 1px solid var(--border-color); background: var(--input-bg); cursor: pointer; }
.status-chip.vip { background: rgba(16, 185, 129, 0.16); border-color: rgba(16, 185, 129, 0.5); color: #34d399; }
.status-chip.free { background: rgba(99, 102, 241, 0.15); border-color: rgba(99, 102, 241, 0.45); color: #c7d2fe; }
.user-badge { background: var(--input-bg); padding: 6px 11px; border-radius: 20px; font-size: 12px; border: 1px solid var(--border-color); }
.pinned-bar { background: var(--accent-soft); border-bottom: 1px solid var(--border-color); padding: 8px 16px; font-size: 12.5px; display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.content-area { flex-grow: 1; display: none; overflow: hidden; }
.content-area.active { display: flex; flex-direction: column; }
.chat-box { flex-grow: 1; overflow-y: auto; padding: 16px 18px; display: flex; flex-direction: column; gap: 14px; }
.welcome-box { max-width: 780px; margin: auto; text-align: center; padding: 16px; }
.welcome-box h2 { font-size: 20px; margin-bottom: 8px; }
.welcome-box p { color: var(--text-muted); font-size: 13.5px; margin-bottom: 16px; }
.quick-prompts { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 9px; text-align: right; }
.prompt-chip { background: var(--sidebar-bg); border: 1px solid var(--border-color); padding: 11px 13px; border-radius: 13px; cursor: pointer; font-size: 12.5px; color: var(--text-main); text-align: right; }
.prompt-chip:hover { border-color: var(--accent-color); background: var(--accent-soft); }
.msg-wrapper { display: flex; flex-direction: column; max-width: 82%; }
.msg-wrapper.user { align-self: flex-start; }
.msg-wrapper.bot { align-self: flex-end; }
.msg { padding: 12px 15px; border-radius: 16px; line-height: 1.75; font-size: 14px; word-wrap: break-word; }
.user-msg { background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; }
.bot-msg { background: var(--bot-bubble); color: var(--text-main); border: 1px solid var(--border-color); }
.code-block-wrap { background: #090e1a; border: 1px solid #25334d; border-radius: 12px; margin: 8px 0; overflow: hidden; direction: ltr; text-align: left; }
.code-block-head { display: flex; justify-content: space-between; align-items: center; background: #121b2e; padding: 5px 10px; font-size: 11.5px; color: #94a3b8; }
.code-copy-btn { background: #1e293b; color: #e2e8f0; border: 1px solid #334155; border-radius: 6px; padding: 2px 8px; font-size: 11px; cursor: pointer; }
.code-block-wrap pre { padding: 10px 12px; overflow-x: auto; font-size: 12.5px; color: #e2e8f0; font-family: Consolas, monospace; }
.msg-actions { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
.msg-actions button { background: transparent; border: none; color: var(--text-muted); font-size: 11.5px; cursor: pointer; padding: 3px 7px; border-radius: 6px; }
.msg-actions button:hover { color: var(--text-main); background: var(--accent-soft); }
.msg-images { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.msg-images img { max-width: 175px; max-height: 175px; object-fit: cover; border-radius: 10px; }
.status-hint { font-size: 12px; color: var(--text-muted); margin-bottom: 7px; display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
.mini-link-btn { background: none; border: none; color: var(--text-muted); cursor: pointer; font-size: 11.5px; margin-right: 6px; padding: 2px 6px; border-radius: 6px; }
.chat-input-wrapper { background: var(--sidebar-bg); border-top: 1px solid var(--border-color); padding: 10px 16px; }
.preview-container { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; }
.preview-thumb { position: relative; width: 64px; height: 64px; border-radius: 10px; overflow: hidden; border: 1px solid var(--border-color); }
.preview-thumb img { width: 100%; height: 100%; object-fit: cover; }
.preview-thumb .remove-btn { position: absolute; top: 3px; right: 3px; background: rgba(15, 23, 42, 0.85); color: white; border: none; border-radius: 50%; width: 20px; height: 20px; font-size: 11px; cursor: pointer; }
.chat-input-area { display: flex; gap: 7px; align-items: flex-end; }
.chat-input-area textarea { flex-grow: 1; padding: 10px 13px; background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; color: var(--text-main); font-size: 14px; outline: none; resize: none; min-height: 43px; max-height: 130px; line-height: 1.5; }
.icon-btn { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); width: 43px; height: 43px; border-radius: 12px; cursor: pointer; font-size: 14px; flex-shrink: 0; }
.icon-btn.recording { background: #ef4444; color: white; border-color: #ef4444; }
.send-btn { padding: 0 17px; height: 43px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none; border-radius: 12px; cursor: pointer; font-weight: bold; flex-shrink: 0; }
#camera-modal { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.85); z-index: 2000; justify-content: center; align-items: center; flex-direction: column; padding: 16px; }
#camera-modal video { width: 100%; max-width: 500px; border-radius: 16px; }
.camera-actions { margin-top: 16px; display: flex; gap: 12px; }
.image-studio, .sub-studio { text-align: center; max-width: 860px; margin: 14px auto; width: 100%; padding: 0 16px; overflow-y: auto; }
.studio-card { background: var(--sidebar-bg); border: 1px solid var(--border-color); border-radius: 18px; padding: 20px; text-align: right; }
.prompt-row { display: flex; gap: 8px; margin-bottom: 10px; }
.studio-card input[type="text"] { width: 100%; padding: 11px 13px; background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; color: var(--text-main); outline: none; font-size: 13.5px; margin-bottom: 10px; }
.prompt-row input { margin-bottom: 0; flex: 1; }
.secondary-pill-btn { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); padding: 0 13px; border-radius: 12px; cursor: pointer; font-size: 12px; white-space: nowrap; height: 42px; }
.style-pills { display: flex; flex-wrap: wrap; gap: 7px; justify-content: center; margin-bottom: 10px; }
.style-pill { background: var(--input-bg); border: 1px solid var(--border-color); color: var(--text-muted); padding: 6px 12px; border-radius: 20px; font-size: 12px; cursor: pointer; }
.style-pill.active { background: var(--accent-color); color: white; border-color: var(--accent-color); }
.studio-options-row { display: flex; gap: 10px; justify-content: center; align-items: center; flex-wrap: wrap; margin-bottom: 12px; font-size: 12.5px; color: var(--text-muted); }
.studio-options-row select { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); padding: 6px 10px; border-radius: 10px; outline: none; }
.studio-btn-row { display: flex; gap: 8px; flex-wrap: wrap; }
.studio-btn { flex: 1; min-width: 220px; padding: 12px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none; border-radius: 12px; font-weight: bold; font-size: 14.5px; cursor: pointer; }
.diag-btn { padding: 12px 16px; background: var(--input-bg); color: #c7d2fe; border: 1px solid var(--border-color); border-radius: 12px; font-weight: bold; font-size: 13px; cursor: pointer; }
.diag-box { margin-top: 10px; background: #0b111f; border: 1px solid var(--border-color); border-radius: 12px; padding: 10px 12px; font-size: 12px; color: #cbd5e1; direction: ltr; text-align: left; white-space: pre-wrap; display: none; }
.sub-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin: 14px 0; }
.sub-box { background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 14px; padding: 14px; }
.sub-box.vip-box { border-color: #10b981; }
.price-tag { font-size: 18px; font-weight: bold; color: #34d399; margin: 8px 0; }
.copy-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; background: var(--sidebar-bg); border: 1px solid var(--border-color); padding: 10px 12px; border-radius: 12px; margin-bottom: 10px; font-size: 13px; flex-wrap: wrap; }
.steps-list { margin: 10px 0 14px 18px; color: var(--text-muted); font-size: 13px; line-height: 1.9; }
#image-result { margin-top: 16px; display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
.img-card-item { background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 14px; padding: 8px; }
.img-card-item img { width: 100%; border-radius: 10px; display: block; }
.img-card-actions { display: flex; gap: 6px; margin-top: 8px; flex-wrap: wrap; }
.download-img-btn { display: inline-block; padding: 6px 12px; background: #10b981; color: white; text-decoration: none; border-radius: 8px; font-size: 12px; font-weight: bold; border: none; cursor: pointer; }
.send-to-chat-btn { display: inline-block; padding: 6px 12px; background: #6366f1; color: white; border-radius: 8px; font-size: 12px; font-weight: bold; border: none; cursor: pointer; }
.gallery-header { display: flex; justify-content: space-between; align-items: center; margin-top: 16px; font-size: 12.5px; color: var(--text-muted); }
.gallery-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(110px, 1fr)); gap: 9px; margin-top: 10px; }
.gallery-grid img { width: 100%; height: 110px; object-fit: cover; border-radius: 10px; cursor: pointer; border: 1px solid var(--border-color); }
.toast { position: fixed; bottom: 20px; left: 20px; background: #1e293b; color: #f8fafc; border: 1px solid #475569; padding: 9px 14px; border-radius: 11px; font-size: 12.5px; z-index: 3000; display: none; }
@media (max-width: 768px) {
  aside { width: 62px; padding: 11px 6px; align-items: center; }
  .brand span, .menu-item span, .stats-card, .option-box, .sessions-list, .new-chat-btn span, .session-actions, .plan-banner { display: none; }
  .user-badge, .search-input, .share-label { display: none; }
}
.hidden { display: none !important; }
</style>
</head>
<body>
<div id="toast" class="toast"></div>

<div id="camera-modal">
<video id="camera-stream" autoplay playsinline></video>
<div class="camera-actions">
<button type="button" class="send-btn" id="btn-cam-capture">ثبت عکس</button>
<button type="button" class="send-btn" style="background:#ef4444;" id="btn-cam-close">بستن</button>
</div>
</div>

<aside id="sidebar">
<div class="brand"><div class="ai-quantum-logo"></div><span>هوش مصنوعی آرین</span></div>

<div class="plan-banner">
<div class="plan-banner-top">
<span id="plan-title">طرح رایگان</span>
<span class="free-badge" id="plan-badge">۵ از ۵</span>
</div>
<div>باقیمانده امروز: <strong id="quota-remaining">5</strong> از <strong id="quota-limit">5</strong></div>
<div class="quota-bar"><div class="quota-fill" id="quota-fill"></div></div>
</div>

<button type="button" class="new-chat-btn" id="btn-new-chat"><span>+ گفتگوی جدید</span></button>
<div class="sessions-list" id="sessions-list"></div>

<ul class="menu-list">
<li><button type="button" class="menu-item active" id="nav-chat"><span>چت هوشمند</span></button></li>
<li><button type="button" class="menu-item" id="nav-image"><span>استودیوی تصویر</span></button></li>
<li><button type="button" class="menu-item" id="nav-video"><span>استودیوی ویدیو (Kling 3.0 Turbo)</span></button></li>
<li><button type="button" class="menu-item sub-highlight" id="nav-sub"><span>خرید اشتراک (۱۰ از ۱۰)</span></button></li>
<div class="menu-divider"></div>
<li><button type="button" class="menu-item" id="btn-export-txt"><span>خروجی متن گفتگو</span></button></li>
<li><button type="button" class="menu-item" id="btn-export-json"><span>خروجی پشتیبان JSON</span></button></li>
<li><button type="button" class="menu-item" id="btn-clear-history"><span>پاک کردن گفتگو</span></button></li>
</ul>

<div class="option-box">
<label for="resp-lang"><span>زبان پاسخ:</span></label>
<select id="resp-lang">
<option value="fa" selected>فارسی روان</option>
<option value="en">انگلیسی (English)</option>
<option value="bilingual">دو زبانه (فارسی + انگلیسی)</option>
</select>
</div>
<div class="option-box">
<label for="temp-range"><span>خلاقیت پاسخ:</span><span id="temp-val">0.7</span></label>
<input type="range" id="temp-range" min="0.1" max="1.2" step="0.1" value="0.7">
</div>
<div class="option-box">
<label for="tokens-range"><span>حداکثر طول پاسخ:</span><span id="tokens-val">2048</span></label>
<input type="range" id="tokens-range" min="256" max="4096" step="256" value="2048">
</div>
<div class="option-box">
<label for="custom-sys-prompt"><span>دستور سفارشی مدل:</span></label>
<textarea id="custom-sys-prompt" placeholder="مثلاً: همیشه پاسخ‌ها را با مثال‌های ساده و خلاصه بده..."></textarea>
</div>

<div class="stats-card">
<div>آمار فعالیت شما</div>
<div class="stats-row"><span>پیام‌های امروز:</span><span id="stat-today-used">0</span></div>
<div class="stats-row"><span>کل پیام‌ها:</span><span id="stat-texts">0</span></div>
<div class="stats-row"><span>تصاویر ساخته شده:</span><span id="stat-images">0</span></div>
</div>
<button type="button" class="menu-item" id="btn-logout"><span>خروج از حساب</span></button>
</aside>

<main id="main-app">
<header>
<h3 id="current-title" style="font-size:15px;">چت هوشمند و تحلیل</h3>
<div class="header-controls">
<input type="text" id="chat-search" class="search-input" placeholder="جستجو در چت...">
<select id="chat-engine" class="mode-select">
<option value="flash_lite_31" selected>چت ۱: 3.1 Flash Lite</option>
<option value="bale_auto">چت ۲: مدل فعال اکانت (بله)</option>
</select>
<select id="ai-mode" class="mode-select">
<option value="general">دستیار همه‌کاره</option>
<option value="coder">برنامه‌نویس حرفه‌ای</option>
<option value="teacher">معلم و توضیح ساده</option>
<option value="creative">ایده‌پرداز و نویسنده</option>
<option value="analyst">تحلیل‌گر دقیق</option>
<option value="concise">کوتاه و مستقیم</option>
<option value="translator">مترجم حرفه‌ای</option>
<option value="strategist">مشاور استراتژی</option>
</select>
<button type="button" class="header-icon-btn" id="btn-compact">جمع‌وجور</button>
<button type="button" class="header-icon-btn" id="btn-regen">تولید مجدد</button>
<button type="button" class="header-icon-btn" id="btn-share"><span class="share-label">کپی پاسخ</span></button>
<button type="button" class="header-icon-btn" id="btn-refresh-quota" title="بررسی آنی اشتراک">↻</button>
<button type="button" class="header-icon-btn" id="btn-theme"><span id="theme-icon">☀️</span></button>
<button type="button" class="status-chip free" id="header-plan-chip">طرح رایگان • ۵ از ۵</button>
<div class="user-badge"><span id="display-name">کاربر</span></div>
</div>
</header>

<div id="pinned-bar" class="pinned-bar hidden">
<div id="pinned-text">پیام پین‌شده: </div>
<button type="button" class="mini-act" id="btn-unpin">✕</button>
</div>

<div id="chat-tab" class="content-area active">
<div class="chat-box" id="chat-box">
<div class="welcome-box" id="welcome-box">
<h2>سلام! چطور می‌توانم کمکتان کنم؟</h2>
<p>در طرح رایگان روزانه <strong>۵ پیام</strong> و با اشتراک ماهانه <strong>۱۰ پیام در روز</strong> می‌توانید ارسال کنید.</p>
<div class="quick-prompts">
<button type="button" class="prompt-chip" data-prompt="این تصاویر را با هم مقایسه کن و نکات مهمشان را بگو.">مقایسه و تحلیل چند تصویر</button>
<button type="button" class="prompt-chip" data-prompt="یک ایده خلاقانه برای کسب‌وکار یا تولید محتوا به من بده.">ایده‌پردازی خلاقانه</button>
<button type="button" class="prompt-chip" data-prompt="این متن یا کد را بررسی کن و نسخه بهینه‌ترش را بنویس:">بررسی و اصلاح کد یا متن</button>
<button type="button" class="prompt-chip" data-prompt="یک برنامه روزانه منظم برای مطالعه و کار به من پیشنهاد بده.">برنامه‌ریزی روزانه</button>
<button type="button" class="prompt-chip" data-prompt="مزایا و معایب و ریسک‌های این موضوع را به صورت دقیق تحلیل کن:">تحلیل مزایا و معایب</button>
<button type="button" class="prompt-chip" data-prompt="این متن را به انگلیسی روان و حرفه‌ای ترجمه کن:">ترجمه تخصصی</button>
</div>
</div>
</div>

<div class="chat-input-wrapper">
<div class="status-hint">
<span id="voice-status">سهمیه باقی‌مانده امروز: 5 از 5 پیام</span>
<div>
<button type="button" class="mini-link-btn" id="btn-go-sub">خرید اشتراک</button>
<button type="button" class="mini-link-btn" id="btn-stop-speech">توقف خواندن</button>
<button type="button" class="mini-link-btn" id="btn-clear-draft">پاک‌سازی متن</button>
</div>
</div>
<div id="preview-box" class="preview-container hidden"></div>
<div class="chat-input-area">
<input type="file" id="file-input" accept="image/*" multiple class="hidden">
<button type="button" class="icon-btn" id="btn-attach" title="آپلود عکس">📎</button>
<button type="button" class="icon-btn" id="btn-cam-open" title="دوربین">📷</button>
<button type="button" class="icon-btn" id="mic-btn" title="تایپ صوتی">🎤</button>
<textarea id="user-msg" rows="1" placeholder="پیام خود را بنویسید... (Enter برای ارسال، Shift+Enter خط جدید)"></textarea>
<button type="button" class="send-btn" id="btn-send">ارسال</button>
</div>
</div>
</div>

<div id="image-tab" class="content-area">
<div class="image-studio">
<div class="studio-card">
<h2 style="margin-bottom:6px;font-size:19px;text-align:center;">استودیوی تولید تصویر Gemini 3.1 Flash Lite Image</h2>
<p style="color:var(--text-muted);margin-bottom:13px;font-size:13px;text-align:center;">تولید و رندر مستقیم با مدل تصویر Gemini</p>
<div class="prompt-row">
<input type="text" id="img-prompt" placeholder="مثلاً: یک فضانورد ایرانی روی مریخ در غروب آفتاب...">
<button type="button" class="secondary-pill-btn" id="btn-random-prompt">ایده تصادفی</button>
</div>
<input type="text" id="img-neg-prompt" placeholder="موارد ناخواسته (اختیاری، مثلاً: تار، بی‌کیفیت، واترمارک...)">
<div class="style-pills" id="style-pills">
<button type="button" class="style-pill active" data-style="photorealistic, ultra detailed, 8k, cinematic lighting">واقع‌گرایانه</button>
<button type="button" class="style-pill" data-style="anime style, vibrant colors, studio ghibli inspired, detailed">انیمه</button>
<button type="button" class="style-pill" data-style="3d render, unreal engine 5, octane render, smooth lighting">سه‌بعدی</button>
<button type="button" class="style-pill" data-style="cyberpunk, neon lights, futuristic city, sci-fi">سایبرپانک</button>
<button type="button" class="style-pill" data-style="digital oil painting, artistic brushstrokes, masterpiece">نقاشی دیجیتال</button>
<button type="button" class="style-pill" data-style="minimalist vector logo design, clean lines, modern">لوگو و مینیمال</button>
</div>
<div class="style-pills" id="ratio-pills">
<button type="button" class="style-pill active" data-ratio="1:1">مربعی (1:1)</button>
<button type="button" class="style-pill" data-ratio="9:16">عمودی (9:16)</button>
<button type="button" class="style-pill" data-ratio="16:9">افقی (16:9)</button>
<button type="button" class="style-pill" data-ratio="4:3">استاندارد (4:3)</button>
</div>
<div class="studio-options-row">
<label for="img-filter">افکت تصویر:</label>
<select id="img-filter">
<option value="" selected>بدون افکت اضافی</option>
<option value="dramatic rim light, moody atmosphere">نورپردازی سینمایی</option>
<option value="vibrant neon glow, night atmosphere">نئون و شب</option>
<option value="clean studio background, minimal composition">مینیمال و تمیز</option>
<option value="sharp focus, high contrast, rich textures">جزئیات بالا</option>
</select>
<label for="img-size">کیفیت:</label>
<select id="img-size">
<option value="1K" selected>1K استاندارد</option>
<option value="2K">2K باکیفیت</option>
</select>
<label for="img-count">تعداد:</label>
<select id="img-count">
<option value="1" selected>1 تصویر</option>
<option value="2">2 تصویر</option>
</select>
</div>
<div class="studio-btn-row">
<button type="button" class="studio-btn" id="btn-make-image">ساخت و رندر تصویر</button>
<button type="button" class="diag-btn" id="btn-diag-image">عیب‌یابی تصویر</button>
</div>
<div id="diag-box" class="diag-box"></div>
<div id="image-result"></div>
<div class="gallery-header">
<span>گالری تصاویر ساخته شده</span>
<button type="button" class="mini-link-btn" id="btn-clear-gallery">پاک کردن گالری</button>
</div>
<div class="gallery-grid" id="image-gallery"></div>
</div>
</div>
</div>

<div id="video-tab" class="content-area">
<div class="image-studio">
<div class="studio-card">
<h2 style="margin-bottom:6px;font-size:19px;text-align:center;">استودیوی ویدیو Kling 3.0 Turbo</h2>
<p style="color:var(--text-muted);margin-bottom:13px;font-size:13px;text-align:center;">مسیر پیش‌فرض <code>/text-to-video/kling-3.0-turbo</code> (قابل تغییر با <code>KLING_VIDEO_PATH</code> و کلید <code>KLING_API_KEY</code>)</p>
<input type="text" id="vid-prompt" placeholder="مثلاً: Close-up: A single drop of water falls from the tip...">
<div class="studio-options-row">
<label for="vid-duration">مدت زمان:</label>
<select id="vid-duration">
<option value="5" selected>5 ثانیه</option>
<option value="10">10 ثانیه</option>
</select>
<label for="vid-ratio">نسبت تصویر:</label>
<select id="vid-ratio">
<option value="16:9" selected>افقی (16:9)</option>
<option value="9:16">عمودی (9:16)</option>
<option value="1:1">مربعی (1:1)</option>
</select>
</div>
<div class="studio-btn-row">
<button type="button" class="studio-btn" id="btn-make-video">ساخت ویدیو با Kling 3.0 Turbo</button>
<button type="button" class="diag-btn" id="btn-diag-video">عیب‌یابی Kling 3.0 Turbo</button>
</div>
<div id="vid-diag-box" class="diag-box"></div>
<div id="video-result" style="margin-top:14px;"></div>
</div>
</div>
</div>

<div id="sub-tab" class="content-area">
<div class="sub-studio">
<div class="studio-card">
<h2 style="margin-bottom:6px;font-size:19px;text-align:center;">ارتقا حساب و خرید اشتراک ماهانه</h2>
<p style="color:var(--text-muted);margin-bottom:14px;font-size:13px;text-align:center;">برای افزایش سقف روزانه پیام‌ها از ۵ به ۱۰ پیام در روز، اشتراک ماهانه تهیه کنید.</p>

<div class="sub-grid">
<div class="sub-box">
<h3>طرح رایگان</h3>
<div class="price-tag">۰ تومان</div>
<p style="font-size:12.5px;color:var(--text-muted);">• سقف روزانه: <strong>۵ پیام در روز</strong></p>
</div>
<div class="sub-box vip-box">
<h3>اشتراک ویژه ماهانه (۳۰ روزه)</h3>
<div class="price-tag">۴۰۰,۰۰۰ تومان / ماه</div>
<p style="font-size:12.5px;color:var(--text-muted);">• سقف روزانه: <strong>۱۰ پیام در روز</strong></p>
</div>
</div>

<div class="copy-row">
<div>شماره کارت واریز: <strong dir="ltr">6037991241576150</strong></div>
<button type="button" class="secondary-pill-btn" id="btn-copy-card">کپی شماره کارت</button>
</div>

<div class="copy-row">
<div>آیدی روبیکا: <strong dir="ltr">@Aryanyasin13911394</strong></div>
<button type="button" class="secondary-pill-btn" id="btn-copy-rubika">کپی آیدی روبیکا</button>
</div>

<ol class="steps-list">
<li>مبلغ <strong>۴۰۰,۰۰۰ تومان</strong> را به کارت <strong>6037991241576150</strong> واریز کنید.</li>
<li>رسید را به <strong>@Aryanyasin13911394</strong> در روبیکا بفرستید.</li>
<li>پس از فعال‌سازی، وضعیت شما بلافاصله به «دارای اشتراک • ۱۰ از ۱۰» تغییر می‌کند.</li>
</ol>

<input type="text" id="sub-note" placeholder="کد پیگیری یا توضیح کوتاه (اختیاری)...">
<button type="button" class="studio-btn" id="btn-submit-sub">ثبت درخواست فعال‌سازی اشتراک</button>
<div id="sub-status-msg" style="margin-top:12px;font-size:13px;color:#34d399;"></div>
</div>
</div>
</div>
</main>

<script>
(function() {
  var NL = String.fromCharCode(10);
  var CARD_NO = "6037991241576150";
  var RUBIKA_HANDLE = "@Aryanyasin13911394";
  var PREF_KEY = "arian_prefs_v1";

  var params = new URLSearchParams(window.location.search);
  var userName = params.get("name") || "کاربر";
  var userPhone = params.get("phone") || "09000000000";
  var sessionId = "default";
  var imgsList = [];
  var camStream = null;
  var imgStyle = "photorealistic, ultra detailed, 8k, cinematic lighting";
  var imgRatio = "1:1";
  var rec = null;
  var recording = false;
  var lastReplyPlain = "";
  var lastUserPrompt = "";
  var toastTimer = null;

  var quotaState = { is_vip: false, daily_limit: 5, daily_used: 0, remaining: 5, is_blocked: false };
  var samplePrompts = [
    "یک کارگاه مدرن طراحی لباس با نورپردازی گرم و میز کار چوبی و پارچه‌های نفیس",
    "یک شهر آینده‌نگر با قطارهای معلق در شب و بازتاب نور در آب",
    "یک کیک شکلاتی حرفه‌ای روی میز سنگی با نور طبیعی پنجره",
    "یک نقاشی دیجیتال از کتابخانه‌ای باستانی با فانوس‌های درخشان و درختان کهن"
  ];

  function byId(id) { return document.getElementById(id); }
  function onClick(id, fn) { var el = byId(id); if (el) el.addEventListener("click", fn); }
  function showToast(msg) {
    var t = byId("toast"); if (!t) return;
    t.textContent = msg; t.style.display = "block";
    clearTimeout(toastTimer); toastTimer = setTimeout(function() { t.style.display = "none"; }, 2800);
  }
  function escapeHtml(str) {
    return String(str || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function savePrefs() {
    try {
      localStorage.setItem(PREF_KEY, JSON.stringify({
        engine: byId("chat-engine").value, lang: byId("resp-lang").value, mode: byId("ai-mode").value,
        temp: byId("temp-range").value, tokens: byId("tokens-range").value, customPrompt: byId("custom-sys-prompt").value,
        compact: document.body.classList.contains("compact"), light: document.body.classList.contains("light-theme")
      }));
    } catch (e) {}
  }
  function loadPrefs() {
    try {
      var raw = localStorage.getItem(PREF_KEY); if (!raw) return;
      var p = JSON.parse(raw);
      if (p.engine && byId("chat-engine")) byId("chat-engine").value = p.engine;
      if (p.lang) byId("resp-lang").value = p.lang;
      if (p.mode) byId("ai-mode").value = p.mode;
      if (p.temp) { byId("temp-range").value = p.temp; byId("temp-val").textContent = p.temp; }
      if (p.tokens) { byId("tokens-range").value = p.tokens; byId("tokens-val").textContent = p.tokens; }
      if (p.customPrompt) byId("custom-sys-prompt").value = p.customPrompt;
      if (p.compact) document.body.classList.add("compact");
      if (p.light) { document.body.classList.add("light-theme"); byId("theme-icon").textContent = "🌙"; }
    } catch (e) {}
  }
  function formatBotHtml(rawText) {
    var parts = String(rawText || "").split("```"), out = "";
    for (var i = 0; i < parts.length; i++) {
      if (i % 2 === 0) out += escapeHtml(parts[i]).split(NL).join("<br>");
      else {
        var block = parts[i], nl = block.indexOf(NL), lang = "code", code = block;
        if (nl !== -1) { lang = block.slice(0, nl).trim() || "code"; code = block.slice(nl + 1); }
        out += '<div class="code-block-wrap"><div class="code-block-head"><span>' + escapeHtml(lang) +
          '</span><button type="button" class="code-copy-btn" data-code="' + encodeURIComponent(code) + '">کپی کد</button></div><pre>' + escapeHtml(code) + '</pre></div>';
      }
    }
    return out;
  }
  function exportBotFile(fmt, contentText) {
    showToast("در حال ساخت فایل " + fmt.toUpperCase() + "...");
    fetch("/api/export-file", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ format: fmt, title: "پاسخ هوش مصنوعی آرین", content: contentText || "" })
    })
    .then(function(r) {
      if (!r.ok) return r.json().then(function(d) { throw new Error(d.message || "خطا در ساخت فایل"); });
      return r.blob();
    })
    .then(function(blob) {
      var extMap = { docx: "docx", xlsx: "xlsx", pptx: "pptx", pdf: "pdf" };
      var url = URL.createObjectURL(blob);
      var a = document.createElement("a");
      a.href = url;
      a.download = "arian-output." + (extMap[fmt] || "docx");
      a.click();
      setTimeout(function() { URL.revokeObjectURL(url); }, 2000);
      showToast("فایل " + fmt.toUpperCase() + " دانلود شد");
    })
    .catch(function(err) { showToast("⚠️ " + (err && err.message ? err.message : "خطا در ساخت فایل")); });
  }
  function updateQuotaUI(info) {
    if (!info) return;
    quotaState = info;
    var lim = parseInt(info.daily_limit || 5, 10) || 5;
    var used = parseInt(info.daily_used || 0, 10) || 0;
    var rem = info.is_blocked ? 0 : Math.max(0, lim - used);
    byId("plan-title").textContent = info.plan_label || (info.is_vip ? "دارای اشتراک" : "طرح رایگان");
    byId("plan-badge").textContent = rem + " از " + lim;
    byId("plan-badge").className = info.is_vip ? "vip-badge" : "free-badge";
    byId("quota-remaining").textContent = String(rem);
    byId("quota-limit").textContent = String(lim);
    byId("quota-fill").style.width = Math.max(0, Math.min(100, (rem / lim) * 100)) + "%";
    byId("header-plan-chip").textContent = (info.is_vip ? "دارای اشتراک" : "طرح رایگان") + " • " + rem + " از " + lim;
    byId("header-plan-chip").className = "status-chip " + (info.is_vip ? "vip" : "free");
    byId("stat-today-used").textContent = String(used);
    byId("stat-texts").textContent = String(info.text_count || 0);
    byId("stat-images").textContent = String(info.image_count || 0);
    byId("voice-status").textContent = info.is_blocked ? "حساب شما مسدود است." : ("سهمیه باقی‌مانده امروز: " + rem + " از " + lim + " پیام");
  }
  function refreshQuota(silent) {
    fetch("/api/quota", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phone: userPhone, name: userName }) })
      .then(function(r) { return r.json(); })
      .then(function(d) { if (d && d.status === "success" && d.quota) { updateQuotaUI(d.quota); if (!silent) showToast("وضعیت اشتراک بروزرسانی شد"); } });
  }
  function switchTab(tab, title, navId) {
    ["chat-tab", "image-tab", "video-tab", "sub-tab"].forEach(function(id) { byId(id).classList.toggle("active", id === tab); });
    ["nav-chat", "nav-image", "nav-video", "nav-sub"].forEach(function(id) { byId(id).classList.toggle("active", id === navId); });
    byId("current-title").textContent = title;
  }
  function appendMsg(role, text, images, save) {
    var w = byId("welcome-box"); if (w) w.style.display = "none";
    var box = byId("chat-box");
    var wrap = document.createElement("div"); wrap.className = "msg-wrapper " + (role === "user" ? "user" : "bot");
    var div = document.createElement("div"); div.className = "msg " + (role === "user" ? "user-msg" : "bot-msg");
    if (role === "user") div.innerHTML = escapeHtml(text).split(NL).join("<br>");
    else { div.innerHTML = formatBotHtml(text); lastReplyPlain = text || ""; }
    if (images && images.length) {
      var g = document.createElement("div"); g.className = "msg-images";
      images.forEach(function(src) { var im = document.createElement("img"); im.src = src; g.appendChild(im); });
      div.appendChild(g);
    }
    wrap.appendChild(div);
    if (role !== "user") {
      var act = document.createElement("div"); act.className = "msg-actions";
      var bCopy = document.createElement("button"); bCopy.type = "button"; bCopy.textContent = "کپی";
      bCopy.onclick = function() { navigator.clipboard.writeText(text || ""); showToast("کپی شد"); };
      var bSpeak = document.createElement("button"); bSpeak.type = "button"; bSpeak.textContent = "خواندن";
      bSpeak.onclick = function() { if ("speechSynthesis" in window) { speechSynthesis.cancel(); var u = new SpeechSynthesisUtterance(text || ""); u.lang = "fa-IR"; speechSynthesis.speak(u); } };
      var bPin = document.createElement("button"); bPin.type = "button"; bPin.textContent = "پین";
      bPin.onclick = function() { byId("pinned-text").textContent = "پیام پین‌شده: " + (text || "").slice(0, 120); byId("pinned-bar").classList.remove("hidden"); };
      var bDocx = document.createElement("button"); bDocx.type = "button"; bDocx.textContent = "Word";
      bDocx.onclick = function() { exportBotFile("docx", text || ""); };
      var bXlsx = document.createElement("button"); bXlsx.type = "button"; bXlsx.textContent = "Excel";
      bXlsx.onclick = function() { exportBotFile("xlsx", text || ""); };
      var bPptx = document.createElement("button"); bPptx.type = "button"; bPptx.textContent = "PPT";
      bPptx.onclick = function() { exportBotFile("pptx", text || ""); };
      var bPdf = document.createElement("button"); bPdf.type = "button"; bPdf.textContent = "PDF";
      bPdf.onclick = function() { exportBotFile("pdf", text || ""); };
      act.appendChild(bCopy); act.appendChild(bSpeak); act.appendChild(bPin);
      act.appendChild(bDocx); act.appendChild(bXlsx); act.appendChild(bPptx); act.appendChild(bPdf);
      wrap.appendChild(act);
    }
    box.appendChild(wrap); box.scrollTop = box.scrollHeight;
    if (save) {
      fetch("/api/history/save", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phone: userPhone, session_id: sessionId, role: role, content: text || "" }) });
    }
  }
  function loadSessions() {
    fetch("/api/sessions", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phone: userPhone }) })
      .then(function(r) { return r.json(); })
      .then(function(d) {
        var list = byId("sessions-list"); list.innerHTML = "";
        (d.sessions || []).forEach(function(s) {
          var item = document.createElement("div"); item.className = "session-item" + (s.id === sessionId ? " active" : "");
          var t = document.createElement("span"); t.className = "session-title"; t.textContent = s.title || "گفتگو";
          t.onclick = function() { sessionId = s.id; loadSessions(); loadHistory(); };
          item.appendChild(t); list.appendChild(item);
        });
      });
  }
  function loadHistory() {
    fetch("/api/history", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phone: userPhone, session_id: sessionId }) })
      .then(function(r) { return r.json(); })
      .then(function(d) {
        var box = byId("chat-box");
        Array.from(box.querySelectorAll(".msg-wrapper")).forEach(function(n) { n.remove(); });
        var msgs = d.messages || [];
        if (byId("welcome-box")) byId("welcome-box").style.display = msgs.length ? "none" : "block";
        msgs.forEach(function(m) { appendMsg(m.role === "assistant" ? "bot" : "user", m.content, [], false); });
      });
  }
  function sendMessage(overrideText) {
    var ta = byId("user-msg");
    var msg = (overrideText !== undefined ? overrideText : ta.value).trim();
    if (!msg && !imgsList.length) return;
    if (quotaState.is_blocked) { showToast("حساب شما مسدود است."); return; }
    if (quotaState.remaining <= 0) { showToast("سقف پیام امروز تمام شد."); switchTab("sub-tab", "خرید اشتراک", "nav-sub"); return; }
    if (overrideText === undefined) ta.value = "";
    lastUserPrompt = msg;
    var sentImgs = imgsList.slice();
    imgsList = []; byId("preview-box").innerHTML = ""; byId("preview-box").classList.add("hidden");
    appendMsg("user", msg || "[تحلیل تصویر]", sentImgs, true);
    fetch("/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        phone: userPhone, name: userName, session_id: sessionId, message: msg, images: sentImgs,
        engine: (byId("chat-engine") ? byId("chat-engine").value : "flash_lite_31"),
        mode: byId("ai-mode").value, temperature: parseFloat(byId("temp-range").value || "0.7"),
        max_tokens: parseInt(byId("tokens-range").value || "2048", 10),
        custom_prompt: byId("custom-sys-prompt").value, lang: byId("resp-lang").value
      })
    })
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (d.quota) updateQuotaUI(d.quota);
      if (d.status === "success") appendMsg("bot", d.reply, [], true);
      else appendMsg("bot", "⚠️ " + (d.message || "خطا"), [], false);
    });
  }
  function renderGallery(list) {
    var g = byId("image-gallery"); g.innerHTML = "";
    (list || []).forEach(function(src) {
      var im = document.createElement("img"); im.src = src;
      im.onclick = function() { byId("image-result").innerHTML = '<div class="img-card-item"><img src="' + src + '"></div>'; };
      g.appendChild(im);
    });
  }
  function saveGallery(urls) {
    try {
      var cur = JSON.parse(localStorage.getItem("arian_gallery_" + userPhone) || "[]");
      urls.forEach(function(u) { cur.unshift(u); });
      cur = cur.slice(0, 16);
      localStorage.setItem("arian_gallery_" + userPhone, JSON.stringify(cur));
      renderGallery(cur);
    } catch (e) {}
  }

  byId("display-name").textContent = userName;
  loadPrefs();
  onClick("nav-chat", function() { switchTab("chat-tab", "چت هوشمند و تحلیل", "nav-chat"); });
  onClick("nav-image", function() { switchTab("image-tab", "استودیوی تصویر Gemini", "nav-image"); });
  onClick("nav-video", function() { switchTab("video-tab", "استودیوی ویدیو Kling 3.0 Turbo", "nav-video"); });
  onClick("nav-sub", function() { switchTab("sub-tab", "ارتقا حساب و خرید اشتراک", "nav-sub"); refreshQuota(true); });
  onClick("header-plan-chip", function() { switchTab("sub-tab", "ارتقا حساب و خرید اشتراک", "nav-sub"); refreshQuota(true); });
  onClick("btn-go-sub", function() { switchTab("sub-tab", "ارتقا حساب و خرید اشتراک", "nav-sub"); refreshQuota(true); });
  onClick("btn-refresh-quota", function() { refreshQuota(false); });
  onClick("btn-new-chat", function() {
    sessionId = "s_" + Date.now();
    fetch("/api/sessions/create", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phone: userPhone, session_id: sessionId, title: "گفتگوی جدید" }) }).then(function() { loadSessions(); loadHistory(); });
  });
  onClick("btn-clear-history", function() {
    fetch("/api/history/clear", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phone: userPhone, session_id: sessionId }) }).then(function() { loadHistory(); showToast("گفتگو پاک شد"); });
  });
  onClick("btn-export-txt", function() {
    var txt = Array.from(document.querySelectorAll(".msg")).map(function(m) { return m.innerText; }).join(NL + "---" + NL);
    var a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([txt], { type: "text/plain;charset=utf-8" })); a.download = "arian-chat.txt"; a.click();
  });
  onClick("btn-export-json", function() {
    fetch("/api/history", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phone: userPhone, session_id: sessionId }) })
      .then(function(r) { return r.json(); })
      .then(function(d) { var a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(d.messages || [], null, 2)], { type: "application/json" })); a.download = "arian-chat.json"; a.click(); });
  });
  onClick("btn-compact", function() { document.body.classList.toggle("compact"); savePrefs(); });
  onClick("btn-theme", function() { document.body.classList.toggle("light-theme"); byId("theme-icon").textContent = document.body.classList.contains("light-theme") ? "🌙" : "☀️"; savePrefs(); });
  onClick("btn-regen", function() { if (lastUserPrompt) sendMessage(lastUserPrompt); });
  onClick("btn-share", function() { if (lastReplyPlain) { navigator.clipboard.writeText(lastReplyPlain); showToast("آخرین پاسخ کپی شد"); } });
  onClick("btn-stop-speech", function() { if ("speechSynthesis" in window) speechSynthesis.cancel(); });
  onClick("btn-clear-draft", function() { byId("user-msg").value = ""; });
  onClick("btn-unpin", function() { byId("pinned-bar").classList.add("hidden"); });
  onClick("btn-logout", function() { window.location.href = "/"; });
  onClick("btn-send", function() { sendMessage(); });
  byId("user-msg").addEventListener("keydown", function(e) { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(); } });
  byId("chat-search").addEventListener("input", function() {
    var q = this.value.trim().toLowerCase();
    document.querySelectorAll(".msg-wrapper").forEach(function(w) { w.style.display = (!q || w.innerText.toLowerCase().indexOf(q) !== -1) ? "" : "none"; });
  });
  document.querySelectorAll(".prompt-chip").forEach(function(b) { b.onclick = function() { byId("user-msg").value = b.getAttribute("data-prompt") || ""; byId("user-msg").focus(); }; });
  byId("temp-range").oninput = function() { byId("temp-val").textContent = this.value; savePrefs(); };
  byId("tokens-range").oninput = function() { byId("tokens-val").textContent = this.value; savePrefs(); };
  ["chat-engine", "resp-lang", "ai-mode", "custom-sys-prompt"].forEach(function(id) {
    var el = byId(id); if (el) el.addEventListener("change", savePrefs);
  });

  onClick("btn-attach", function() { byId("file-input").click(); });
  byId("file-input").onchange = function(e) {
    Array.from(e.target.files || []).forEach(function(f) {
      var r = new FileReader();
      r.onload = function(ev) {
        imgsList.push(ev.target.result);
        var box = byId("preview-box"); box.classList.remove("hidden");
        var t = document.createElement("div"); t.className = "preview-thumb";
        t.innerHTML = '<img src="' + ev.target.result + '"><button type="button" class="remove-btn">×</button>';
        t.querySelector(".remove-btn").onclick = function() { t.remove(); };
        box.appendChild(t);
      };
      r.readAsDataURL(f);
    });
  };
  onClick("btn-cam-open", function() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;
    navigator.mediaDevices.getUserMedia({ video: true }).then(function(s) { camStream = s; byId("camera-stream").srcObject = s; byId("camera-modal").style.display = "flex"; });
  });
  onClick("btn-cam-capture", function() {
    var v = byId("camera-stream"), c = document.createElement("canvas");
    c.width = v.videoWidth || 640; c.height = v.videoHeight || 480;
    c.getContext("2d").drawImage(v, 0, 0);
    imgsList.push(c.toDataURL("image/jpeg", 0.85));
    byId("preview-box").classList.remove("hidden");
    var t = document.createElement("div"); t.className = "preview-thumb";
    t.innerHTML = '<img src="' + imgsList[imgsList.length - 1] + '">';
    byId("preview-box").appendChild(t);
    byId("btn-cam-close").click();
  });
  onClick("btn-cam-close", function() { if (camStream) camStream.getTracks().forEach(function(t) { t.stop(); }); byId("camera-modal").style.display = "none"; });
  onClick("mic-btn", function() {
    var SR = window.SpeechRecognition || window.webkitSpeechRecognition; if (!SR) return;
    if (!recording) { rec = new SR(); rec.lang = "fa-IR"; rec.onresult = function(e) { byId("user-msg").value += e.results[0][0].transcript; }; rec.start(); recording = true; byId("mic-btn").classList.add("recording"); }
    else { rec.stop(); recording = false; byId("mic-btn").classList.remove("recording"); }
  });

  document.querySelectorAll("#style-pills .style-pill").forEach(function(b) {
    b.onclick = function() { document.querySelectorAll("#style-pills .style-pill").forEach(function(x) { x.classList.remove("active"); }); b.classList.add("active"); imgStyle = b.getAttribute("data-style") || imgStyle; };
  });
  document.querySelectorAll("#ratio-pills .style-pill").forEach(function(b) {
    b.onclick = function() { document.querySelectorAll("#ratio-pills .style-pill").forEach(function(x) { x.classList.remove("active"); }); b.classList.add("active"); imgRatio = b.getAttribute("data-ratio") || "1:1"; };
  });
  onClick("btn-random-prompt", function() { byId("img-prompt").value = samplePrompts[Math.floor(Math.random() * samplePrompts.length)]; });
  onClick("btn-clear-gallery", function() { localStorage.removeItem("arian_gallery_" + userPhone); renderGallery([]); });
  onClick("btn-diag-image", function() {
    var box = byId("diag-box"); box.style.display = "block"; box.textContent = "Checking...";
    fetch("/api/image/diag").then(function(r) { return r.json(); }).then(function(d) { box.textContent = JSON.stringify(d, null, 2); });
  });
  onClick("btn-make-image", function() {
    var prompt = byId("img-prompt").value.trim(); if (!prompt) { showToast("توضیح تصویر را وارد کنید"); return; }
    var res = byId("image-result"); res.innerHTML = '<div style="color:var(--text-muted);">در حال ساخت تصویر با Gemini...</div>';
    fetch("/api/image", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        phone: userPhone, prompt: prompt, negative_prompt: byId("img-neg-prompt").value.trim(),
        style: imgStyle, filter: byId("img-filter").value, aspect_ratio: imgRatio,
        image_size: byId("img-size").value, count: parseInt(byId("img-count").value || "1", 10)
      })
    })
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (d.status !== "success" || !d.images || !d.images.length) { res.innerHTML = '<div style="color:#f87171;">⚠️ ' + escapeHtml(d.message || "خطا") + '</div>'; return; }
      res.innerHTML = "";
      d.images.forEach(function(src, idx) {
        var card = document.createElement("div"); card.className = "img-card-item";
        card.innerHTML = '<img src="' + src + '"><div class="img-card-actions"><a class="download-img-btn" download="arian-img-' + (idx + 1) + '.png" href="' + src + '">دانلود</a><button type="button" class="send-to-chat-btn">ارسال به چت</button></div>';
        card.querySelector(".send-to-chat-btn").onclick = function() { imgsList.push(src); switchTab("chat-tab", "چت هوشمند و تحلیل", "nav-chat"); showToast("تصویر به چت منتقل شد"); };
        res.appendChild(card);
      });
      saveGallery(d.images); refreshQuota(true);
    });
  });

  onClick("btn-diag-video", function() {
    var box = byId("vid-diag-box"); box.style.display = "block"; box.textContent = "Checking...";
    fetch("/api/video/diag").then(function(r) { return r.json(); }).then(function(d) { box.textContent = JSON.stringify(d, null, 2); });
  });
  onClick("btn-make-video", function() {
    var prompt = byId("vid-prompt").value.trim(); if (!prompt) { showToast("توضیح ویدیو را وارد کنید"); return; }
    var res = byId("video-result"); res.innerHTML = '<div style="color:var(--text-muted);">در حال ارسال درخواست به Kling 3.0 Turbo...</div>';
    fetch("/api/video", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phone: userPhone, prompt: prompt, duration: byId("vid-duration").value, aspect_ratio: byId("vid-ratio").value }) })
      .then(function(r) { return r.json(); })
      .then(function(d) { res.innerHTML = '<pre style="background:var(--input-bg);padding:12px;border-radius:12px;direction:ltr;text-align:left;overflow:auto;">' + escapeHtml(JSON.stringify(d, null, 2)) + '</pre>'; });
  });

  onClick("btn-copy-card", function() { navigator.clipboard.writeText(CARD_NO); showToast("شماره کارت کپی شد"); });
  onClick("btn-copy-rubika", function() { navigator.clipboard.writeText(RUBIKA_HANDLE); showToast("آیدی روبیکا کپی شد"); });
  onClick("btn-submit-sub", function() {
    fetch("/api/subscription/request", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phone: userPhone, name: userName, note: byId("sub-note").value.trim() }) })
      .then(function(r) { return r.json(); })
      .then(function(d) { byId("sub-status-msg").textContent = d.status === "success" ? "درخواست شما ثبت شد." : (d.message || "خطا"); });
  });

  document.addEventListener("click", function(e) {
    if (e.target && e.target.classList.contains("code-copy-btn")) {
      navigator.clipboard.writeText(decodeURIComponent(e.target.getAttribute("data-code") || ""));
      showToast("کد کپی شد");
    }
  });

  try { renderGallery(JSON.parse(localStorage.getItem("arian_gallery_" + userPhone) || "[]")); } catch (e) {}
  refreshQuota(true); loadSessions(); loadHistory();
})();
</script>
</body>
</html>"""


def no_cache_response(html_str, replacements=None):
    html_out = html_str.replace("__GOOGLE_META__", GOOGLE_VERIFICATION_META)
    if replacements:
        for k, v in replacements.items():
            html_out = html_out.replace(k, v)
    resp = make_response(render_template_string(html_out))
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    return resp


@app.route("/robots.txt")
def robots_txt():
    base_url = request.host_url.rstrip("/")
    body = f"User-agent: *\nAllow: /\nDisallow: /admin\nDisallow: /admin1\nDisallow: /api/\nSitemap: {base_url}/sitemap.xml\n"
    resp = make_response(body)
    resp.headers["Content-Type"] = "text/plain; charset=utf-8"
    return resp


@app.route("/sitemap.xml")
def sitemap_xml():
    base_url = request.host_url.rstrip("/")
    today = today_str()
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="[http://www.sitemaps.org/schemas/sitemap/0.9](http://www.sitemaps.org/schemas/sitemap/0.9)"><url><loc>{base_url}/</loc><lastmod>{today}</lastmod></url></urlset>'
    resp = make_response(xml)
    resp.headers["Content-Type"] = "application/xml; charset=utf-8"
    return resp


@app.route("/")
def home():
    return no_cache_response(LOGIN_PAGE)


@app.route("/admin")
def admin_blocked():
    return "Not Found", 404


@app.route("/admin1")
def admin1_page():
    if not is_admin_authenticated(request):
        return no_cache_response(ADMIN_LOCK_PAGE, {"__ERR_MSG__": ""})
    return no_cache_response(ADMIN_PAGE)


@app.route("/admin1/auth", methods=["POST"])
def admin1_auth():
    ip = get_client_ip(request)
    now = time.time()
    rec = ADMIN_FAILED_ATTEMPTS.get(ip)
    if rec and rec.get("locked_until", 0) > now:
        return jsonify({"status": "error", "message": "تلاش زیاد است."}), 429
    pin = str((request.json or {}).get("pin") or "").strip()
    if pin != ADMIN_PIN:
        fails = (rec.get("fails", 0) if rec else 0) + 1
        locked_until = now + ADMIN_LOCK_SECONDS if fails >= ADMIN_MAX_FAILS else 0
        ADMIN_FAILED_ATTEMPTS[ip] = {"fails": fails, "locked_until": locked_until}
        return jsonify({"status": "error", "message": "رمز نادرست است."}), 401
    ADMIN_FAILED_ATTEMPTS.pop(ip, None)
    resp = make_response(jsonify({"status": "success"}))
    resp.set_cookie(ADMIN_COOKIE_NAME, make_admin_token(), httponly=True, samesite="Lax", path="/", max_age=60 * 60 * 12)
    return resp


@app.route("/admin1/logout", methods=["POST"])
def admin1_logout():
    resp = make_response(jsonify({"status": "success"}))
    resp.delete_cookie(ADMIN_COOKIE_NAME, path="/")
    return resp


@app.route("/do-login", methods=["POST"])
def do_login():
    name = (request.form.get("name") or "").strip() or "کاربر"
    phone = (request.form.get("phone") or "").strip() or "09000000000"
    return redirect(f"/app?name={urllib.parse.quote(name)}&phone={urllib.parse.quote(phone)}")


@app.route("/app")
def chat_page():
    return no_cache_response(APP_PAGE)


@app.route("/api/quota", methods=["POST"])
def api_quota():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    name = (data.get("name") or "").strip() or "کاربر"
    conn = get_db()
    cursor = conn.cursor()
    quota = get_user_quota_info(cursor, phone, name)
    conn.commit()
    conn.close()
    return jsonify({"status": "success", "quota": quota})


@app.route("/api/sessions", methods=["POST"])
def api_sessions():
    phone = ((request.json or {}).get("phone") or "").strip() or "09000000000"
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, title, created_at FROM sessions WHERE phone = ? ORDER BY created_at DESC", (phone,))
    rows = [{"id": r[0], "title": r[1], "created_at": r[2]} for r in cursor.fetchall()]
    if not rows:
        rows = [{"id": "default", "title": "گفتگوی اصلی", "created_at": ""}]
    conn.close()
    return jsonify({"status": "success", "sessions": rows})


@app.route("/api/sessions/create", methods=["POST"])
def api_sessions_create():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    sid = (data.get("session_id") or "").strip() or f"s_{int(time.time())}"
    title = (data.get("title") or "گفتگوی جدید").strip()[:60]
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("INSERT OR REPLACE INTO sessions (id, phone, title, created_at) VALUES (?, ?, ?, ?)", (sid, phone, title, str(datetime.datetime.now())))
    conn.commit()
    conn.close()
    return jsonify({"status": "success"})


@app.route("/api/history", methods=["POST"])
def api_history():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    sid = (data.get("session_id") or "default").strip()
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT role, content, timestamp FROM chat_history WHERE phone = ? AND session_id = ? ORDER BY id ASC", (phone, sid))
    msgs = [{"role": r[0], "content": r[1], "timestamp": r[2]} for r in cursor.fetchall()]
    conn.close()
    return jsonify({"status": "success", "messages": msgs})


@app.route("/api/history/save", methods=["POST"])
def api_history_save():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    sid = (data.get("session_id") or "default").strip()
    role = (data.get("role") or "user").strip()
    content = data.get("content") or ""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO chat_history (phone, session_id, role, content, timestamp) VALUES (?, ?, ?, ?, ?)", (phone, sid, role, content, str(datetime.datetime.now())))
    conn.commit()
    conn.close()
    return jsonify({"status": "success"})


@app.route("/api/history/clear", methods=["POST"])
def api_history_clear():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    sid = (data.get("session_id") or "default").strip()
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM chat_history WHERE phone = ? AND session_id = ?", (phone, sid))
    conn.commit()
    conn.close()
    return jsonify({"status": "success"})


@app.route("/api/chat", methods=["POST"])
def api_chat():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    name = (data.get("name") or "").strip() or "کاربر"
    sid = (data.get("session_id") or "default").strip()
    msg = (data.get("message") or "").strip()
    imgs = data.get("images") or []
    engine = (data.get("engine") or "flash_lite_31").strip()
    mode = (data.get("mode") or "general").strip()
    temp = float(data.get("temperature") or 0.7)
    max_tokens = int(data.get("max_tokens") or 2048)
    custom_prompt = (data.get("custom_prompt") or "").strip()
    lang = (data.get("lang") or "fa").strip()

    conn = get_db()
    cursor = conn.cursor()
    quota = get_user_quota_info(cursor, phone, name)
    if quota["is_blocked"]:
        conn.close()
        return jsonify({"status": "error", "message": "حساب شما مسدود است.", "quota": quota}), 403
    if quota["remaining"] <= 0:
        conn.close()
        return jsonify({"status": "error", "message": "سقف پیام روزانه تمام شده است.", "quota": quota}), 429

    cursor.execute("SELECT role, content FROM chat_history WHERE phone = ? AND session_id = ? ORDER BY id DESC LIMIT 8", (phone, sid))
    hist_rows = list(reversed(cursor.fetchall()))
    history = [{"role": r[0], "parts": [r[1] or ""]} for r in hist_rows]

    pil_images = []
    for src in (imgs or [])[:4]:
        try:
            if isinstance(src, str) and "," in src:
                raw_b64 = src.split(",", 1)[1]
                pil_images.append(Image.open(io.BytesIO(base64.b64decode(raw_b64))).convert("RGB"))
        except Exception:
            pass

    reply = call_gemini_chat_by_engine(
        engine=engine,
        history=history,
        message=msg or "این تصاویر را تحلیل کن.",
        pil_images=pil_images,
        mode=mode,
        temperature=temp,
        max_tokens=max_tokens,
        custom_prompt=custom_prompt,
        lang=lang,
    )

    now_date = today_str()
    cursor.execute(
        """
        UPDATE users
        SET text_count = COALESCE(text_count, 0) + 1,
            daily_date = ?,
            daily_used = CASE WHEN daily_date = ? THEN COALESCE(daily_used, 0) + 1 ELSE 1 END
        WHERE phone = ?
        """,
        (now_date, now_date, phone),
    )
    quota = get_user_quota_info(cursor, phone, name)
    conn.commit()
    conn.close()
    return jsonify({"status": "success", "reply": reply, "quota": quota})


@app.route("/api/image/diag", methods=["GET"])
def api_image_diag():
    keys = get_image_api_keys()
    return jsonify({
        "status": "success",
        "image_model": GEMINI_IMAGE_MODEL,
        "keys_count": len(keys),
        "has_genai_new": genai_new is not None,
        "has_genai_legacy": genai_legacy is not None,
    })


@app.route("/api/image", methods=["POST"])
def api_image():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    prompt = (data.get("prompt") or "").strip()
    neg = (data.get("negative_prompt") or "").strip()
    style = (data.get("style") or "").strip()
    flt = (data.get("filter") or "").strip()
    aspect_ratio = (data.get("aspect_ratio") or "1:1").strip()
    image_size = (data.get("image_size") or "1K").strip()
    count = int(data.get("count") or 1)

    if not prompt:
        return jsonify({"status": "error", "message": "توضیح تصویر را وارد کنید."}), 400

    full_prompt = ", ".join([p for p in [prompt, style, flt] if p])
    if neg:
        full_prompt += f" | avoid: {neg}"

    urls, model_used, err = generate_images_with_gemini(full_prompt, count=count, aspect_ratio=aspect_ratio, image_size=image_size)
    if not urls:
        return jsonify({"status": "error", "message": err or "تصویری تولید نشد.", "model": model_used}), 500

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET image_count = COALESCE(image_count, 0) + ? WHERE phone = ?", (len(urls), phone))
    conn.commit()
    conn.close()
    return jsonify({"status": "success", "images": urls, "model": model_used})


@app.route("/api/video/diag", methods=["GET"])
def api_video_diag():
    keys = get_kling_api_keys()
    return jsonify({
        "status": "success",
        "base_url": KLING_BASE_URL,
        "video_path": KLING_VIDEO_PATH,
        "keys_count": len(keys),
    })


@app.route("/api/video", methods=["POST"])
def api_video():
    data = request.json or {}
    prompt = (data.get("prompt") or "").strip()
    duration = int(data.get("duration") or 5)
    aspect_ratio = (data.get("aspect_ratio") or "16:9").strip()
    if not prompt:
        return jsonify({"status": "error", "message": "توضیح ویدیو را وارد کنید."}), 400
    res, err = create_kling_video_task(prompt, duration=duration, aspect_ratio=aspect_ratio)
    if err:
        return jsonify({"status": "error", "message": err}), 502
    return jsonify({"status": "success", "result": res})


@app.route("/api/export-file", methods=["POST"])
def api_export_file():
    data = request.json or {}
    fmt = (data.get("format") or "docx").lower().strip()
    title = (data.get("title") or "خروجی هوش مصنوعی آرین").strip()
    content = (data.get("content") or "").strip()
    lines = [ln.strip() for ln in content.splitlines() if ln.strip()] or [title]

    buf = io.BytesIO()
    if fmt == "docx":
        doc = Document()
        doc.add_heading(title, level=1)
        for ln in lines:
            doc.add_paragraph(ln)
        doc.save(buf)
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name="arian-output.docx", mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    if fmt == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = "Output"
        ws.append(["ردیف", "محتوا"])
        for i, ln in enumerate(lines, start=1):
            ws.append([i, ln])
        wb.save(buf)
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name="arian-output.xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    if fmt == "pptx":
        deck = generate_deck_in_batches(title, total_slides=6, source_content=content)
        build_rich_pptx(deck, buf, theme_name="forest")
        return send_file(buf, as_attachment=True, download_name="arian-output.pptx", mimetype="application/vnd.openxmlformats-officedocument.presentationml.presentation")

    if fmt == "pdf":
        c = canvas.Canvas(buf)
        y = 780
        c.drawString(50, y, title[:90])
        y -= 28
        for ln in lines[:35]:
            c.drawString(50, y, ln[:105])
            y -= 20
            if y < 60:
                c.showPage()
                y = 780
        c.save()
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name="arian-output.pdf", mimetype="application/pdf")

    return jsonify({"status": "error", "message": "فرمت نامعتبر است."}), 400


@app.route("/api/subscription/request", methods=["POST"])
def api_sub_request():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    name = (data.get("name") or "").strip() or "کاربر"
    note = (data.get("note") or "").strip()
    conn = get_db()
    cursor = conn.cursor()
    get_user_quota_info(cursor, phone, name)
    cursor.execute(
        "INSERT INTO subscription_requests (phone, name, tracking_note, created_at, status) VALUES (?, ?, ?, ?, 'pending')",
        (phone, name, note, str(datetime.datetime.now())),
    )
    conn.commit()
    conn.close()
    return jsonify({"status": "success"})


@app.route("/api/admin/dashboard", methods=["POST"])
def api_admin_dashboard():
    if not is_admin_authenticated(request):
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT phone, name, text_count, image_count, is_vip, vip_expires, daily_date, daily_used, is_blocked FROM users ORDER BY last_login DESC")
    now_date = today_str()
    users = []
    for r in cursor.fetchall():
        users.append({
            "phone": r[0],
            "name": r[1] or "کاربر",
            "text_count": r[2] or 0,
            "image_count": r[3] or 0,
            "is_vip": int(r[4] or 0) == 1,
            "vip_expires": r[5] or "",
            "daily_used": int(r[7] or 0) if r[6] == now_date else 0,
            "is_blocked": int(r[8] or 0) == 1,
        })
    cursor.execute("SELECT id, phone, name, tracking_note, created_at, status FROM subscription_requests ORDER BY id DESC")
    reqs = [{"id": r[0], "phone": r[1], "name": r[2], "tracking_note": r[3], "created_at": r[4], "status": r[5]} for r in cursor.fetchall()]
    conn.close()
    return jsonify({"status": "success", "users": users, "requests": reqs})


@app.route("/api/admin/set_vip", methods=["POST"])
def api_admin_set_vip():
    if not is_admin_authenticated(request):
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    data = request.json or {}
    phone = (data.get("phone") or "").strip()
    if not phone:
        return jsonify({"status": "error", "message": "شماره تلفن الزامی است."}), 400
    name = (data.get("name") or "کاربر").strip()
    is_vip = 1 if int(data.get("is_vip") or 0) == 1 else 0
    days = int(data.get("days") or 30)
    req_id = data.get("req_id")
    reset_daily = int(data.get("reset_daily") or 0)

    exp = (datetime.date.today() + datetime.timedelta(days=days)).isoformat() if is_vip else ""
    conn = get_db()
    cursor = conn.cursor()
    get_user_quota_info(cursor, phone, name)
    cursor.execute("UPDATE users SET is_vip = ?, vip_expires = ? WHERE phone = ?", (is_vip, exp, phone))
    if reset_daily:
        cursor.execute("UPDATE users SET daily_date = ?, daily_used = 0 WHERE phone = ?", (today_str(), phone))
    if req_id:
        cursor.execute("UPDATE subscription_requests SET status = 'approved' WHERE id = ?", (req_id,))
    conn.commit()
    conn.close()
    return jsonify({"status": "success", "message": "وضعیت اشتراک کاربر بروزرسانی شد."})


@app.route("/api/admin/reset_daily", methods=["POST"])
def api_admin_reset_daily():
    if not is_admin_authenticated(request):
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    phone = ((request.json or {}).get("phone") or "").strip()
    if not phone:
        return jsonify({"status": "error", "message": "شماره تلفن الزامی است."}), 400
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET daily_date = ?, daily_used = 0 WHERE phone = ?", (today_str(), phone))
    conn.commit()
    conn.close()
    return jsonify({"status": "success", "message": "سهمیه امروز ریست شد."})


@app.route("/api/admin/toggle_block", methods=["POST"])
def api_admin_toggle_block():
    if not is_admin_authenticated(request):
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    data = request.json or {}
    phone = (data.get("phone") or "").strip()
    block = 1 if int(data.get("block") or 0) == 1 else 0
    if not phone:
        return jsonify({"status": "error", "message": "شماره تلفن الزامی است."}), 400
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET is_blocked = ? WHERE phone = ?", (block, phone))
    conn.commit()
    conn.close()
    return jsonify({"status": "success", "message": "وضعیت مسدودیت تغییر کرد."})


@app.route("/api/admin/reject_request", methods=["POST"])
def api_admin_reject_request():
    if not is_admin_authenticated(request):
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    req_id = (request.json or {}).get("req_id")
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE subscription_requests SET status = 'rejected' WHERE id = ?", (req_id,))
    conn.commit()
    conn.close()
    return jsonify({"status": "success", "message": "درخواست رد شد."})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
