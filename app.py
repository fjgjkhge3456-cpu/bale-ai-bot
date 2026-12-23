import base64
import datetime
import hashlib
import hmac
import io
import json
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request

from flask import Flask, jsonify, make_response, redirect, render_template_string, request
from PIL import Image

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

# --- تنظیمات عمومی و دیتابیس ---
DB_PATH = os.environ.get("DB_PATH", "arian_ai.db")
GOOGLE_VERIFICATION_META = os.environ.get("GOOGLE_VERIFICATION_META", "").strip()

FREE_DAILY_LIMIT = int(os.environ.get("FREE_DAILY_LIMIT", "5"))
VIP_DAILY_LIMIT = int(os.environ.get("VIP_DAILY_LIMIT", "10"))
SUBSCRIPTION_PRICE = os.environ.get("SUBSCRIPTION_PRICE", "400,000")
CARD_NUMBER = os.environ.get("CARD_NUMBER", "6037991241576150")
RUBIKA_ID = os.environ.get("RUBIKA_ID", "@Aryanyasin13911394")

ADMIN_PIN = os.environ.get("ADMIN_PIN", "1391").strip()
ADMIN_COOKIE_NAME = "arian_admin_auth"
ADMIN_SECRET = os.environ.get("ADMIN_SECRET", "arian-admin-secret-key-change-me")
ADMIN_MAX_FAILS = 5
ADMIN_LOCK_SECONDS = 300
ADMIN_FAILED_ATTEMPTS = {}

# مدل‌های پیش‌فرض 3.1 Flash-Lite (قابل تغییر با متغیر محیطی روی Render)
GEMINI_CHAT_MODEL = os.environ.get("GEMINI_CHAT_MODEL", "gemini-3.1-flash-lite-preview").strip()
GEMINI_IMAGE_MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-lite-image-preview").strip()
GEMINI_IMAGE_CANDIDATES = [
    GEMINI_IMAGE_MODEL,
    "gemini-3.1-flash-lite-image-preview",
    "gemini-2.5-flash-image",
]
IMAGE_REQUEST_TIMEOUT = int(os.environ.get("IMAGE_REQUEST_TIMEOUT", "60"))

KLING_BASE_URL = os.environ.get("KLING_BASE_URL", "https://api-singapore.klingai.com").rstrip("/")
KLING_VIDEO_PATH = os.environ.get("KLING_VIDEO_PATH", "/text-to-video/kling-3.0-turbo").strip()
VIDEO_REQUEST_TIMEOUT = int(os.environ.get("VIDEO_REQUEST_TIMEOUT", "60"))


def today_str():
    return datetime.date.today().isoformat()


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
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
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT,
            phone TEXT,
            title TEXT,
            created_at TEXT,
            PRIMARY KEY (id, phone)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT,
            session_id TEXT DEFAULT 'default',
            role TEXT,
            content TEXT,
            timestamp TEXT
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS subscription_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT,
            name TEXT,
            tracking_note TEXT,
            created_at TEXT,
            status TEXT DEFAULT 'pending'
        )
    """)
    conn.commit()
    conn.close()


init_db()


def get_client_ip(req):
    xff = (req.headers.get("X-Forwarded-For") or "").strip()
    if xff:
        return xff.split(",")[0].strip()
    return (req.remote_addr or "unknown").strip()


def make_admin_token():
    msg = f"admin1:{ADMIN_PIN}".encode("utf-8")
    return hmac.new(ADMIN_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def is_admin_authenticated(req):
    token = (req.cookies.get(ADMIN_COOKIE_NAME) or "").strip()
    if not token:
        return False
    return hmac.compare_digest(token, make_admin_token())


def _parse_key_list(raw):
    if not raw:
        return []
    parts = []
    for chunk in str(raw).replace("\n", ",").split(","):
        k = chunk.strip()
        if k and k not in parts:
            parts.append(k)
    return parts


def get_gemini_api_keys():
    keys = []
    for env_name in ("GEMINI_API_KEYS", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        for k in _parse_key_list(os.environ.get(env_name, "")):
            if k not in keys:
                keys.append(k)
    return keys


def get_image_api_keys():
    keys = []
    for env_name in ("GEMINI_IMAGE_API_KEY", "GEMINI_IMAGE_KEY", "GEMINI_API_KEYS", "GEMINI_API_KEY"):
        for k in _parse_key_list(os.environ.get(env_name, "")):
            if k not in keys:
                keys.append(k)
    return keys


def get_kling_api_keys():
    keys = []
    for env_name in ("KLING_API_KEYS", "KLING_API_KEY"):
        for k in _parse_key_list(os.environ.get(env_name, "")):
            if k not in keys:
                keys.append(k)
    return keys


def build_system_instruction(mode="general", lang="fa", custom_prompt=""):
    mode_map = {
        "general": "You are Arian AI, a helpful, accurate, and friendly assistant.",
        "coder": "You are a senior software engineer. Provide clean, well-structured, runnable code with brief explanations.",
        "teacher": "You are a patient teacher. Explain complex ideas simply with clear examples.",
        "creative": "You are a creative writer and strategist. Deliver original, engaging ideas.",
        "analyst": "You are a sharp analyst. Break down pros, cons, risks, and trade-offs objectively.",
        "concise": "Be concise, direct, and structured.",
        "translator": "You are a professional translator. Preserve tone, nuance, and accuracy.",
        "strategist": "You are a practical business and product strategist.",
    }
    lang_map = {
        "fa": "Respond in fluent, natural Persian (فارسی).",
        "en": "Respond in clear English.",
        "bilingual": "Respond in Persian with concise English equivalents for key terms.",
    }
    parts = [mode_map.get(mode, mode_map["general"]), lang_map.get(lang, lang_map["fa"])]
    if custom_prompt:
        parts.append(f"User custom instruction: {custom_prompt}")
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
):
    keys = get_gemini_api_keys()
    if not keys:
        return "⚠️ کلید GEMINI_API_KEY در متغیرهای محیطی تنظیم نشده است."

    sys_inst = build_system_instruction(mode=mode, lang=lang, custom_prompt=custom_prompt)
    last_err = ""

    if genai_new is not None:
        contents = []
        for turn in history or []:
            role = "user" if turn.get("role") == "user" else "model"
            txt = " ".join(str(p) for p in (turn.get("parts") or []) if p)
            if txt:
                contents.append({"role": role, "parts": [{"text": txt}]})

        user_parts = []
        if message:
            user_parts.append({"text": message})
        for im in pil_images or []:
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=85)
            user_parts.append({
                "inline_data": {
                    "mime_type": "image/jpeg",
                    "data": base64.b64encode(buf.getvalue()).decode("utf-8"),
                }
            })
        if user_parts:
            contents.append({"role": "user", "parts": user_parts})

        for key in keys:
            try:
                client = genai_new.Client(api_key=key)
                cfg = None
                if genai_types is not None:
                    cfg = genai_types.GenerateContentConfig(
                        system_instruction=sys_inst,
                        temperature=float(temperature),
                        max_output_tokens=int(max_tokens),
                    )
                resp = client.models.generate_content(
                    model=GEMINI_CHAT_MODEL,
                    contents=contents,
                    config=cfg,
                )
                txt = getattr(resp, "text", None)
                if txt and txt.strip():
                    return txt.strip()
            except Exception as e:
                last_err = str(e)

    if genai_legacy is not None:
        for key in keys:
            try:
                genai_legacy.configure(api_key=key)
                model = genai_legacy.GenerativeModel(
                    model_name=GEMINI_CHAT_MODEL,
                    system_instruction=sys_inst,
                )
                payload = []
                if message:
                    payload.append(message)
                for im in pil_images or []:
                    payload.append(im)
                resp = model.generate_content(
                    payload,
                    generation_config={
                        "temperature": float(temperature),
                        "max_output_tokens": int(max_tokens),
                    },
                )
                txt = getattr(resp, "text", None)
                if txt and txt.strip():
                    return txt.strip()
            except Exception as e:
                last_err = str(e)

    return f"⚠️ خطا در دریافت پاسخ از Gemini: {last_err or 'نامشخص'}"


def _extract_images_from_sdk_response(resp, count=1):
    urls = []
    candidates = getattr(resp, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline = getattr(part, "inline_data", None)
            if inline is not None:
                data = getattr(inline, "data", None)
                mime = getattr(inline, "mime_type", None) or "image/png"
                if data:
                    if isinstance(data, bytes):
                        b64 = base64.b64encode(data).decode("utf-8")
                    else:
                        b64 = str(data)
                    urls.append(f"data:{mime};base64,{b64}")
                    if len(urls) >= count:
                        return urls
    return urls


def generate_images_with_gemini(prompt, count=1, aspect_ratio="1:1", image_size="1K"):
    keys = get_image_api_keys()
    if not keys:
        return [], "none", "کلید تصویر Gemini تنظیم نشده است."

    candidates = [
        m for m in dict.fromkeys([
            GEMINI_IMAGE_MODEL,
            "gemini-3.1-flash-lite-image-preview",
            "gemini-2.5-flash-image",
        ])
        if m and "2.0-flash-exp-image-generation" not in m
    ]
    errors = []
    full_prompt = f"{prompt} (aspect ratio {aspect_ratio}, {image_size})"

    for model_name in candidates:
        for key in keys:
            # 1) تلاش با SDK رسمی google-genai (موتور رندر)
            if genai_new is not None:
                try:
                    client = genai_new.Client(api_key=key)
                    cfg = None
                    if genai_types is not None:
                        cfg = genai_types.GenerateContentConfig(
                            response_modalities=["IMAGE", "TEXT"],
                        )
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=full_prompt,
                        config=cfg,
                    )
                    urls = _extract_images_from_sdk_response(resp, count=count)
                    if urls:
                        return urls, f"sdk:{model_name}", ""
                except Exception as e:
                    errors.append(f"sdk/{model_name}: {e}")

            # 2) Fallback مستقیم به REST Gemini Image API
            try:
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{urllib.parse.quote(model_name)}:generateContent?key={urllib.parse.quote(key)}"
                )
                body = {
                    "contents": [{"parts": [{"text": full_prompt}]}],
                    "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
                }
                req = urllib.request.Request(
                    url,
                    data=json.dumps(body).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=IMAGE_REQUEST_TIMEOUT) as resp:
                    data = json.loads(resp.read().decode("utf-8"))

                urls = []
                for cand in data.get("candidates") or []:
                    parts = ((cand.get("content") or {}).get("parts")) or []
                    for part in parts:
                        inline = part.get("inlineData") or part.get("inline_data")
                        if inline and inline.get("data"):
                            mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
                            urls.append(f"data:{mime};base64,{inline['data']}")
                            if len(urls) >= count:
                                return urls, f"rest:{model_name}", ""
                if urls:
                    return urls, f"rest:{model_name}", ""
            except urllib.error.HTTPError as e:
                errors.append(f"rest/{model_name}: HTTP {e.code}")
                if e.code == 429:
                    time.sleep(1.5)
                    continue
            except Exception as e:
                errors.append(f"rest/{model_name}: {e}")

    return [], "none", " | ".join(errors[-3:]) or "تولید تصویر از Gemini ناموفق بود."


def create_kling_video_task(prompt, duration=5, aspect_ratio="16:9"):
    keys = get_kling_api_keys()
    if not keys:
        return None, "کلید KLING_API_KEY تنظیم نشده است."

    path = KLING_VIDEO_PATH if KLING_VIDEO_PATH.startswith("/") else f"/{KLING_VIDEO_PATH}"
    url = f"{KLING_BASE_URL}{path}"
    payload = {
        "prompt": prompt,
        "duration": str(duration),
        "aspect_ratio": aspect_ratio,
    }

    last_err = ""
    for api_key in keys:
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=VIDEO_REQUEST_TIMEOUT) as resp:
                raw_text = resp.read().decode("utf-8")
                parsed = json.loads(raw_text) if raw_text else {}

            data_obj = parsed.get("data") if isinstance(parsed, dict) else {}
            task_id = None
            video_url = None
            if isinstance(data_obj, dict):
                task_id = data_obj.get("task_id") or data_obj.get("id")
                works = data_obj.get("task_result", {}).get("videos") if isinstance(data_obj.get("task_result"), dict) else None
                if works and isinstance(works, list):
                    video_url = works[0].get("url")

            return {"task_id": task_id, "video_url": video_url, "raw": parsed}, None
        except urllib.error.HTTPError as e:
            last_err = f"HTTP Error {e.code}: {e.reason}"
            if e.code == 429:
                time.sleep(2.0)
        except Exception as e:
            last_err = str(e)

    return None, last_err or "خطا در ارتباط با Kling API"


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
        text_count = 0
        image_count = 0
        is_vip = 0
        vip_expires = ""
        daily_used = 0
        is_blocked = 0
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
                exp_date = datetime.date.fromisoformat(vip_expires)
                if datetime.date.today() > exp_date:
                    is_vip = 0
                    vip_expires = ""
                    cursor.execute(
                        "UPDATE users SET is_vip = 0, vip_expires = '' WHERE phone = ?",
                        (phone,),
                    )
            except Exception:
                pass

        if daily_date != now_date:
            daily_used = 0
            cursor.execute(
                "UPDATE users SET daily_date = ?, daily_used = 0 WHERE phone = ?",
                (now_date, phone),
            )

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
<meta name="robots" content="index, follow">
<style>
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; font-family: Tahoma, 'Segoe UI', sans-serif; }
body { background: #070b14; color: #f8fafc; min-height: 100vh; display: flex; justify-content: center; align-items: center; padding: 16px; }
.box { background: #151e32; border: 1px solid #26334d; border-radius: 22px; padding: 32px 24px; width: 100%; max-width: 420px; text-align: center; }
h1 { font-size: 21px; margin-bottom: 8px; }
p { color: #94a3b8; font-size: 13px; margin-bottom: 18px; line-height: 1.7; }
input { width: 100%; padding: 12px 14px; margin-bottom: 10px; background: #0b1120; border: 1px solid #25324b; border-radius: 12px; color: #f8fafc; font-size: 14px; }
button { width: 100%; padding: 13px; background: #6366f1; color: #fff; border: none; border-radius: 12px; font-size: 15px; font-weight: bold; cursor: pointer; }
</style>
</head>
<body>
<div class="box">
<h1>هوش مصنوعی آرین</h1>
<p>چت و تصویر با Gemini 3.1 Flash-Lite و ساخت ویدیو با Kling 3.0 Turbo</p>
<form action="/do-login" method="POST">
<input type="text" name="name" placeholder="نام و نام خانوادگی" required>
<input type="text" name="phone" placeholder="شماره تلفن" required>
<button type="submit">ورود به سامانه</button>
</form>
</div>
</body>
</html>"""


ADMIN_LOCK_PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head><meta charset="UTF-8"><meta name="robots" content="noindex, nofollow"><title>ورود به پنل مدیریت</title></head>
<body style="background:#070b14;color:#fff;font-family:Tahoma;display:flex;justify-content:center;align-items:center;height:100vh;">
<div style="background:#131c30;padding:24px;border-radius:16px;width:320px;text-align:center;">
<h3>پنل مدیریت</h3>
<input type="password" id="pin" placeholder="رمز عبور" style="width:100%;padding:10px;margin:10px 0;">
<button id="go" style="width:100%;padding:10px;background:#6366f1;color:#fff;border:none;border-radius:8px;">ورود</button>
<div id="err" style="color:#f87171;margin-top:8px;">__ERR_MSG__</div>
</div>
<script>
document.getElementById("go").onclick = function() {
  fetch("/admin1/auth", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({pin:document.getElementById("pin").value})})
    .then(r=>r.json()).then(d=>{ if(d.status==="success") location.href="/admin1"; else document.getElementById("err").textContent=d.message; });
};
</script>
</body></html>"""


ADMIN_PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head><meta charset="UTF-8"><meta name="robots" content="noindex, nofollow"><title>مدیریت اشتراک</title></head>
<body style="background:#070b14;color:#fff;font-family:Tahoma;padding:20px;">
<h2>پنل مدیریت اشتراک آرین</h2>
<div style="margin:12px 0;">
<input id="p" placeholder="شماره تلفن" style="padding:8px;">
<input id="d" type="number" value="30" style="padding:8px;width:80px;">
<button id="vip" style="padding:8px 12px;background:#10b981;color:#fff;border:none;border-radius:6px;">فعال‌سازی اشتراک</button>
<a href="/app" style="color:#93c5fd;margin-right:12px;">بازگشت به اپ</a>
</div>
<pre id="out" style="background:#131c30;padding:12px;border-radius:10px;"></pre>
<script>
function load(){ fetch("/api/admin/dashboard",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"}).then(r=>r.json()).then(d=>document.getElementById("out").textContent=JSON.stringify(d,null,2)); }
document.getElementById("vip").onclick = function(){
  fetch("/api/admin/set_vip",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({phone:document.getElementById("p").value,is_vip:1,days:parseInt(document.getElementById("d").value||30),reset_daily:1})}).then(()=>load());
};
load();
</script>
</body></html>"""


APP_PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
__GOOGLE_META__
<title>هوش مصنوعی آرین</title>
<style>
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; font-family: Tahoma, sans-serif; }
body { background: #070b14; color: #f8fafc; height: 100vh; display: flex; overflow: hidden; }
aside { width: 270px; background: #0f1626; border-left: 1px solid #1f2b42; padding: 14px; display: flex; flex-direction: column; gap: 8px; }
.nav-btn { width: 100%; padding: 10px; border-radius: 10px; border: 1px solid #1f2b42; background: #141e33; color: #f8fafc; cursor: pointer; text-align: right; }
.nav-btn.active { background: #6366f1; border-color: #6366f1; font-weight: bold; }
main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
header { padding: 12px 16px; background: #0f1626; border-bottom: 1px solid #1f2b42; display: flex; justify-content: space-between; align-items: center; }
.tab { display: none; flex: 1; overflow-y: auto; padding: 18px; }
.tab.active { display: flex; flex-direction: column; gap: 12px; }
.chat-box { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; }
.msg { padding: 11px 14px; border-radius: 12px; max-width: 80%; line-height: 1.7; }
.user { background: #4f46e5; align-self: flex-start; }
.bot { background: #141e33; border: 1px solid #1f2b42; align-self: flex-end; }
textarea, input, select { width: 100%; padding: 10px 12px; border-radius: 10px; border: 1px solid #25324b; background: #0b1120; color: #f8fafc; }
.btn { padding: 10px 16px; border-radius: 10px; border: none; background: #6366f1; color: #fff; font-weight: bold; cursor: pointer; }
.card { background: #0f1626; border: 1px solid #1f2b42; border-radius: 14px; padding: 16px; max-width: 780px; width: 100%; margin: 0 auto; display: flex; flex-direction: column; gap: 10px; }
img { max-width: 100%; border-radius: 10px; }
</style>
</head>
<body>
<aside>
  <h3>هوش مصنوعی آرین</h3>
  <div id="quota-box" style="font-size:12px;color:#94a3b8;">سهمیه: در حال بارگذاری...</div>
  <button class="nav-btn active" id="nav-chat">چت هوشمند</button>
  <button class="nav-btn" id="nav-img">استودیوی تصویر</button>
  <button class="nav-btn" id="nav-vid">استودیوی ویدیو (Kling)</button>
  <button class="nav-btn" id="nav-sub">خرید اشتراک</button>
</aside>
<main>
  <header>
    <span id="title">چت هوشمند</span>
    <span id="user-lbl">کاربر</span>
  </header>

  <section class="tab active" id="tab-chat">
    <div class="chat-box" id="chat-box"></div>
    <div style="display:flex;gap:8px;">
      <textarea id="msg" rows="2" placeholder="پیام خود را بنویسید..."></textarea>
      <button class="btn" id="send">ارسال</button>
    </div>
  </section>

  <section class="tab" id="tab-img">
    <div class="card">
      <h3>تولید تصویر Gemini 3.1 Flash-Lite Image</h3>
      <input id="img-prompt" placeholder="توضیح تصویر...">
      <div style="display:flex;gap:8px;">
        <select id="img-ratio"><option value="1:1">1:1</option><option value="16:9">16:9</option><option value="9:16">9:16</option></select>
        <button class="btn" id="make-img">ساخت تصویر</button>
      </div>
      <div id="img-out" style="color:#f87171;"></div>
    </div>
  </section>

  <section class="tab" id="tab-vid">
    <div class="card">
      <h3>ساخت ویدیو Kling 3.0 Turbo</h3>
      <input id="vid-prompt" placeholder="توضیح ویدیو...">
      <button class="btn" id="make-vid">ساخت ویدیو</button>
      <div id="vid-out" style="color:#f87171;"></div>
    </div>
  </section>

  <section class="tab" id="tab-sub">
    <div class="card">
      <h3>خرید اشتراک ماهانه</h3>
      <p>کارت: <strong dir="ltr">6037991241576150</strong> | روبیکا: <strong dir="ltr">@Aryanyasin13911394</strong></p>
      <input id="sub-note" placeholder="کد پیگیری یا توضیح...">
      <button class="btn" id="send-sub">ثبت درخواست</button>
      <div id="sub-out" style="color:#34d399;"></div>
    </div>
  </section>
</main>
<script>
const p = new URLSearchParams(location.search);
const phone = p.get("phone") || "09000000000";
const name = p.get("name") || "کاربر";
document.getElementById("user-lbl").textContent = name;

function showTab(id, title, btnId) {
  document.querySelectorAll(".tab").forEach(t=>t.classList.remove("active"));
  document.querySelectorAll(".nav-btn").forEach(b=>b.classList.remove("active"));
  document.getElementById(id).classList.add("active");
  document.getElementById(btnId).classList.add("active");
  document.getElementById("title").textContent = title;
}
document.getElementById("nav-chat").onclick = ()=>showTab("tab-chat","چت هوشمند","nav-chat");
document.getElementById("nav-img").onclick = ()=>showTab("tab-img","استودیوی تصویر","nav-img");
document.getElementById("nav-vid").onclick = ()=>showTab("tab-vid","استودیوی ویدیو","nav-vid");
document.getElementById("nav-sub").onclick = ()=>showTab("tab-sub","خرید اشتراک","nav-sub");

function refreshQuota(){
  fetch("/api/quota",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({phone,name})})
    .then(r=>r.json()).then(d=>{ if(d.quota) document.getElementById("quota-box").textContent = `${d.quota.plan_label}: ${d.quota.remaining} از ${d.quota.daily_limit}`; });
}
refreshQuota();

document.getElementById("send").onclick = function(){
  const box = document.getElementById("chat-box");
  const ta = document.getElementById("msg");
  const message = ta.value.trim();
  if(!message) return;
  ta.value = "";
  box.innerHTML += `<div class="msg user">${message}</div>`;
  fetch("/api/chat",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({phone,name,message})})
    .then(r=>r.json()).then(d=>{
      box.innerHTML += `<div class="msg bot">${d.reply || d.message || "خطا"}</div>`;
      box.scrollTop = box.scrollHeight;
      refreshQuota();
    });
};

document.getElementById("make-img").onclick = function(){
  const out = document.getElementById("img-out");
  out.style.color = "#94a3b8"; out.textContent = "در حال ساخت تصویر با Gemini...";
  fetch("/api/image",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({phone,prompt:document.getElementById("img-prompt").value,aspect_ratio:document.getElementById("img-ratio").value})})
    .then(r=>r.json()).then(d=>{
      if(d.status==="success" && d.images && d.images[0]){
        out.style.color = "#34d399";
        out.innerHTML = `<div>موتور: ${d.engine}</div><img src="${d.images[0]}">`;
      } else { out.style.color = "#f87171"; out.textContent = d.message || "خطا"; }
    });
};

document.getElementById("make-vid").onclick = function(){
  const out = document.getElementById("vid-out");
  out.style.color = "#94a3b8"; out.textContent = "در حال ارسال...";
  fetch("/api/video",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({phone,prompt:document.getElementById("vid-prompt").value})})
    .then(r=>r.json()).then(d=>{
      if(d.status==="success") out.innerHTML = `<pre style="color:#34d399;white-space:pre-wrap;">${JSON.stringify(d,null,2)}</pre>`;
      else { out.style.color = "#f87171"; out.textContent = d.message || "خطا"; }
    });
};

document.getElementById("send-sub").onclick = function(){
  fetch("/api/subscription/request",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({phone,name,note:document.getElementById("sub-note").value})})
    .then(r=>r.json()).then(d=>{ document.getElementById("sub-out").textContent = d.status==="success" ? "درخواست ثبت شد." : d.message; });
};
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
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{base_url}/</loc><lastmod>{today}</lastmod></url></urlset>'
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


@app.route("/api/admin/dashboard", methods=["POST"])
def admin_dashboard():
    if not is_admin_authenticated(request):
        return jsonify({"status": "error", "message": "دسترسی غیرمجاز"}), 401
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT phone, name, is_vip, vip_expires, daily_used, is_blocked FROM users")
    users = cursor.fetchall()
    conn.close()
    return jsonify({"status": "success", "users": users})


@app.route("/api/admin/set_vip", methods=["POST"])
def admin_set_vip():
    if not is_admin_authenticated(request):
        return jsonify({"status": "error", "message": "دسترسی غیرمجاز"}), 401
    data = request.json or {}
    phone = str(data.get("phone") or "").strip()
    days = max(1, min(365, int(data.get("days") or 30)))
    exp_date = (datetime.date.today() + datetime.timedelta(days=days)).isoformat()
    conn = get_db()
    cursor = conn.cursor()
    get_user_quota_info(cursor, phone, "کاربر")
    cursor.execute("UPDATE users SET is_vip = 1, vip_expires = ?, daily_date = ?, daily_used = 0 WHERE phone = ?", (exp_date, today_str(), phone))
    conn.commit()
    conn.close()
    return jsonify({"status": "success"})


@app.route("/api/subscription/request", methods=["POST"])
def subscription_request():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    name = (data.get("name") or "").strip() or "کاربر"
    note = (data.get("note") or "").strip()[:120]
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO subscription_requests (phone, name, tracking_note, created_at, status) VALUES (?, ?, ?, ?, 'pending')", (phone, name, note, str(datetime.datetime.now())))
    conn.commit()
    conn.close()
    return jsonify({"status": "success"})


@app.route("/api/chat", methods=["POST"])
def chat_api():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    name = (data.get("name") or "").strip() or "کاربر"
    message = (data.get("message") or "").strip()
    conn = get_db()
    cursor = conn.cursor()
    quota = get_user_quota_info(cursor, phone, name)
    if quota["is_blocked"] or quota["remaining"] <= 0:
        conn.close()
        return jsonify({"status": "error", "message": "سقف امروز تمام شد یا حساب مسدود است."})
    reply = get_gemini_model_and_chat([], message)
    cursor.execute("INSERT INTO chat_history (phone, session_id, role, content, timestamp) VALUES (?, 'default', 'user', ?, ?)", (phone, message, str(datetime.datetime.now())))
    cursor.execute("INSERT INTO chat_history (phone, session_id, role, content, timestamp) VALUES (?, 'default', 'assistant', ?, ?)", (phone, reply, str(datetime.datetime.now())))
    cursor.execute("UPDATE users SET text_count = text_count + 1, daily_date = ?, daily_used = ? WHERE phone = ?", (today_str(), quota["daily_used"] + 1, phone))
    conn.commit()
    conn.close()
    return jsonify({"status": "success", "reply": reply})


@app.route("/api/image/diag")
def image_diag():
    return jsonify({
        "status": "ok",
        "chat_model": GEMINI_CHAT_MODEL,
        "image_model": GEMINI_IMAGE_MODEL,
        "sdk_available": genai_new is not None,
        "gemini_image_keys": len(get_image_api_keys()),
    })


@app.route("/api/image", methods=["POST"])
def generate_image():
    data = request.get_json(silent=True) or {}
    prompt = (data.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"status": "error", "message": "متن توضیح تصویر خالی است."}), 400
    aspect_ratio = (data.get("aspect_ratio") or "1:1").strip()
    phone = data.get("phone")
    image_urls, engine_used, err_summary = generate_images_with_gemini(prompt, count=1, aspect_ratio=aspect_ratio)
    if not image_urls:
        return jsonify({"status": "error", "message": err_summary or "تصویری تولید نشد."})
    if phone:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET image_count = image_count + ? WHERE phone = ?", (len(image_urls), phone))
        conn.commit()
        conn.close()
    return jsonify({"status": "success", "engine": engine_used, "images": image_urls})


@app.route("/api/video/diag")
def video_diag():
    return jsonify({"status": "ok", "kling_keys": len(get_kling_api_keys()), "base_url": KLING_BASE_URL, "path": KLING_VIDEO_PATH})


@app.route("/api/video", methods=["POST"])
def generate_video():
    data = request.get_json(silent=True) or {}
    prompt = (data.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"status": "error", "message": "متن توضیح ویدیو خالی است."}), 400
    result, err = create_kling_video_task(prompt)
    if err or not result:
        return jsonify({"status": "error", "message": err or "خطا در Kling"})
    return jsonify({"status": "success", **result})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
