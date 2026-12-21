from flask import Flask, render_template_string, request, jsonify, redirect, make_response
import sqlite3
import datetime
import os
import time
import urllib.parse
import urllib.request
import urllib.error
import json
import hmac
import hashlib
import google.generativeai as genai
from PIL import Image
import io
import base64

try:
    from google import genai as genai_new
except Exception:
    genai_new = None

app = Flask(__name__)

FREE_DAILY_LIMIT = 5
VIP_DAILY_LIMIT = 10
SUBSCRIPTION_PRICE = "400,000 تومان"
CARD_NUMBER = "6037991241576150"
RUBIKA_ID = "@Aryanyasin13911394"
ADMIN_PIN = "1391"
ADMIN_COOKIE_NAME = "arian_admin_auth"
ADMIN_SECRET = os.environ.get("ADMIN_SECRET", "arian-secret-key-2026-change-me")

IMAGE_REQUEST_TIMEOUT = 120
IMAGE_MAX_ATTEMPTS_PER_IMAGE = 8
VIDEO_REQUEST_TIMEOUT = 120

KLING_BASE_URL = (os.environ.get("KLING_BASE_URL") or "https://api-singapore.klingai.com").rstrip("/")
KLING_VIDEO_PATH = (os.environ.get("KLING_VIDEO_PATH") or "/text-to-video/kling-4.0-flash").strip()
if not KLING_VIDEO_PATH.startswith("/"):
    KLING_VIDEO_PATH = "/" + KLING_VIDEO_PATH

GEMINI_IMAGE_MODEL = (os.environ.get("GEMINI_IMAGE_MODEL") or "gemini-nano-banana-3").strip()
GEMINI_IMAGE_CANDIDATES = [
    GEMINI_IMAGE_MODEL,
    "gemini-nano-banana-3",
    "gemini-3-pro-image-preview",
    "gemini-2.5-flash-image",
    "gemini-2.0-flash-exp-image-generation",
]
IMAGEN_CANDIDATES = [
    "imagen-3.0-generate-002",
]
GOOGLE_VERIFICATION_META = '<meta name="google-site-verification" content="M-a5wGrn-_9OnJ9qESgr4VKnHcgN8ECNlWJ2uoXQm-8" />'

ADMIN_FAILED_ATTEMPTS = {}
ADMIN_LOCK_SECONDS = 300
ADMIN_MAX_FAILS = 5


def make_admin_token():
    msg = f"admin1:{ADMIN_PIN}".encode("utf-8")
    return hmac.new(ADMIN_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def is_admin_authenticated(req):
    cookie_val = (req.cookies.get(ADMIN_COOKIE_NAME) or "").strip()
    if not cookie_val:
        return False
    expected = make_admin_token()
    return hmac.compare_digest(cookie_val, expected)


def get_client_ip(req):
    xff = (req.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return xff or (req.remote_addr or "unknown")


def _parse_keys(raw_val):
    if not raw_val:
        return []
    return [k.strip() for k in str(raw_val).replace("\n", ",").split(",") if k.strip()]


def get_api_keys():
    keys = _parse_keys(os.environ.get("GEMINI_API_KEY", ""))
    return keys or [""]


def get_image_api_keys():
    img_keys = []
    for env_name in ("GEMINI_IMAGE_API_KEY", "GEMINI_IMAGE_KEY", "GEMINI_API_KEY"):
        for k in _parse_keys(os.environ.get(env_name, "")):
            if k not in img_keys:
                img_keys.append(k)
    return img_keys or [""]


def get_kling_api_keys():
    keys = []
    for env_name in ("KLING_API_KEY", "KLING_API_KEYS"):
        for k in _parse_keys(os.environ.get(env_name, "")):
            if k not in keys:
                keys.append(k)
    return keys


global_key_index = 0
global_img_key_index = 0
global_kling_key_index = 0

SYSTEM_MODES = {
    "general": "تو یک دستیار هوش مصنوعی فارسی‌زبان، دقیق، خوش‌برخورد و حرفه‌ای هستی. پاسخ‌ها را شفاف، منظم و کاربردی بنویس.",
    "coder": "تو یک برنامه‌نویس ارشد و مهندس نرم‌افزار هستی. کدهای تمیز، بهینه، آماده اجرا و بدون خطا بنویس و توضیحات فنی را کوتاه و دقیق بده.",
    "teacher": "تو یک معلم و مربی صبور و نکته‌سنج هستی. مفاهیم را مرحله‌به‌مرحله، ساده، با مثال‌های روشن و قابل فهم توضیح بده.",
    "creative": "تو یک نویسنده، طراح ایده و تولیدکننده محتوای خلاق هستی. متن‌های جذاب، متفاوت و الهام‌بخش بنویس.",
    "analyst": "تو یک تحلیل‌گر دقیق هستی. اطلاعات، تصاویر و مسائل را با ساختار منظم، مزایا/معایب و جمع‌بندی عملی بررسی کن.",
    "concise": "پاسخ‌ها را بسیار کوتاه، مستقیم، بدون حاشیه و در قالب نکات کلیدی یا مراحل سریع بنویس.",
    "translator": "تو یک مترجم حرفه‌ای فارسی و انگلیسی هستی. متون را روان، دقیق و متناسب با لحن اصلی ترجمه کن و در صورت نیاز نکات ظریف را توضیح بده.",
    "strategist": "تو یک مشاور استراتژی و کسب‌وکار هستی. راهکارهای عملی، گام‌به‌گام، واقع‌بینانه و قابل اجرا ارائه بده.",
}

RESPONSE_LANGUAGES = {
    "fa": "پاسخ را به زبان فارسی روان و استاندارد بنویس.",
    "en": "Write the response clearly in English.",
    "bilingual": "پاسخ را به صورت دو زبانه (ابتدا فارسی و سپس ترجمه یا خلاصه انگلیسی) ارائه بده.",
}


def get_gemini_model_and_chat(
    gemini_history,
    message,
    image_objs=None,
    mode="general",
    temperature=0.7,
    max_tokens=2048,
    custom_prompt="",
    lang="fa",
):
    global global_key_index
    keys_list = get_api_keys()
    total_keys = len(keys_list)
    image_objs = image_objs or []
    system_instruction = SYSTEM_MODES.get(mode, SYSTEM_MODES["general"])
    system_instruction = f"{system_instruction}\n{RESPONSE_LANGUAGES.get(lang, RESPONSE_LANGUAGES['fa'])}"
    if custom_prompt:
        system_instruction = f"{system_instruction}\nدستور تکمیلی کاربر: {custom_prompt}"
    temp_val = float(temperature) if temperature is not None else 0.7
    max_out = int(max_tokens) if max_tokens is not None else 2048

    for _ in range(total_keys):
        current_index = global_key_index % total_keys
        current_key = keys_list[current_index]

        try:
            if current_key:
                genai.configure(api_key=current_key)
            else:
                genai.configure()

            model = genai.GenerativeModel(
                "gemini-3-flash-preview",
                system_instruction=system_instruction,
                generation_config={
                    "temperature": temp_val,
                    "max_output_tokens": max_out,
                },
            )
            chat_session = model.start_chat(history=gemini_history)

            content_parts = [message] + image_objs
            response = chat_session.send_message(content_parts)

            if response and response.text:
                used_key_num = current_index + 1
                reply_text = (
                    response.text
                    + f"\n\n<small style='color: #818cf8; opacity: 0.75; font-size: 11.5px;'>کلید {used_key_num} از {total_keys}</small>"
                )
                global_key_index = (global_key_index + 1) % total_keys
                return reply_text
        except Exception:
            global_key_index = (global_key_index + 1) % total_keys
            continue

    return None


def _extract_images_from_sdk_response(response):
    results = []
    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline_data = getattr(part, "inline_data", None)
            if inline_data and getattr(inline_data, "data", None):
                mime = getattr(inline_data, "mime_type", None) or "image/png"
                raw = inline_data.data
                if isinstance(raw, bytes):
                    b64_str = base64.b64encode(raw).decode("ascii")
                else:
                    b64_str = str(raw)
                results.append(f"data:{mime};base64,{b64_str}")
    return results


def _generate_image_interactions(api_key, model_name, prompt_text):
    if genai_new is None:
        return None, "google-genai نصب نیست."
    try:
        client = genai_new.Client(api_key=api_key) if api_key else genai_new.Client()
        interaction = client.interactions.create(
            model=model_name,
            input=prompt_text,
        )
        out = getattr(interaction, "output_image", None)
        raw = getattr(out, "data", None)
        if raw:
            mime = getattr(out, "mime_type", None) or "image/png"
            b64_str = base64.b64encode(raw).decode("ascii") if isinstance(raw, bytes) else str(raw)
            return f"data:{mime};base64,{b64_str}", ""
        return None, f"{model_name} interactions: خروجی تصویری یافت نشد"
    except Exception as e:
        return None, f"{model_name} interactions: {str(e)[:160]}"


def _generate_image_gemini_rest(api_key, model_name, prompt_text, aspect_ratio="1:1", image_size="1K"):
    if not api_key:
        return None, "کلید API تصویری تنظیم نشده است."
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{urllib.parse.quote(model_name)}:generateContent?key={urllib.parse.quote(api_key)}"
    )
    image_cfg = {"aspectRatio": aspect_ratio}
    if ("gemini-3" in model_name or "nano-banana" in model_name) and image_size in ("1K", "2K"):
        image_cfg["imageSize"] = image_size
    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": image_cfg,
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=IMAGE_REQUEST_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for cand in data.get("candidates") or []:
            for part in (cand.get("content") or {}).get("parts") or []:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
                    return f"data:{mime};base64,{inline['data']}", ""
        return None, f"{model_name}: تصویر برنگشت"
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="ignore")
        except Exception:
            body = str(e)
        return None, f"{model_name} ({e.code}): {body[:160]}"
    except Exception as e:
        return None, f"{model_name}: {str(e)[:160]}"


def _generate_image_imagen_rest(api_key, model_name, prompt_text, aspect_ratio="1:1"):
    if not api_key:
        return None, "کلید API تنظیم نشده است."
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{urllib.parse.quote(model_name)}:predict?key={urllib.parse.quote(api_key)}"
    )
    payload = {
        "instances": [{"prompt": prompt_text}],
        "parameters": {"sampleCount": 1, "aspectRatio": aspect_ratio},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=IMAGE_REQUEST_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        preds = data.get("predictions") or []
        if preds and preds[0].get("bytesBase64Encoded"):
            mime = preds[0].get("mimeType") or "image/png"
            return f"data:{mime};base64,{preds[0]['bytesBase64Encoded']}", ""
        return None, f"{model_name}: خروجی خالی"
    except urllib.error.HTTPError as e:
        return None, f"{model_name} ({e.code})"
    except Exception as e:
        return None, f"{model_name}: {str(e)[:120]}"


def generate_images_with_gemini(prompt_text, count=1, aspect_ratio="1:1", image_size="1K"):
    global global_img_key_index
    keys_list = get_image_api_keys()
    total_keys = len(keys_list)
    collected = []
    errors = []
    used_engine = GEMINI_IMAGE_MODEL

    models_to_try = []
    for m in GEMINI_IMAGE_CANDIDATES:
        if m and m not in models_to_try:
            models_to_try.append(m)

    deadline = time.monotonic() + IMAGE_REQUEST_TIMEOUT

    for _ in range(count):
        generated_one = None
        attempts = 0

        for model_name in models_to_try:
            if generated_one or time.monotonic() >= deadline or attempts >= IMAGE_MAX_ATTEMPTS_PER_IMAGE:
                break

            key_tries = min(total_keys, 3)
            for _ in range(key_tries):
                if time.monotonic() >= deadline or attempts >= IMAGE_MAX_ATTEMPTS_PER_IMAGE:
                    break
                attempts += 1
                idx = global_img_key_index % total_keys
                key = keys_list[idx]
                global_img_key_index = (global_img_key_index + 1) % total_keys

                if key and genai_new is not None:
                    img_data, err = _generate_image_interactions(key, model_name, prompt_text)
                    if img_data:
                        generated_one = img_data
                        used_engine = f"{model_name} interactions (key #{idx + 1})"
                        break
                    if err:
                        errors.append(err)

                img_data, err = _generate_image_gemini_rest(key, model_name, prompt_text, aspect_ratio, image_size)
                if img_data:
                    generated_one = img_data
                    used_engine = f"{model_name} (key #{idx + 1})"
                    break
                if err:
                    errors.append(err)

                if time.monotonic() < deadline:
                    try:
                        if key:
                            genai.configure(api_key=key)
                        else:
                            genai.configure()
                        resp = genai.GenerativeModel(model_name).generate_content(prompt_text)
                        imgs = _extract_images_from_sdk_response(resp)
                        if imgs:
                            generated_one = imgs[0]
                            used_engine = f"{model_name} sdk (key #{idx + 1})"
                            break
                    except Exception as e:
                        errors.append(f"{model_name} sdk: {str(e)[:120]}")

        if not generated_one and time.monotonic() < deadline:
            for im_model in IMAGEN_CANDIDATES:
                key_tries = min(total_keys, 2)
                for _ in range(key_tries):
                    if time.monotonic() >= deadline:
                        break
                    idx = global_img_key_index % total_keys
                    key = keys_list[idx]
                    global_img_key_index = (global_img_key_index + 1) % total_keys
                    img_data, err = _generate_image_imagen_rest(key, im_model, prompt_text, aspect_ratio)
                    if img_data:
                        generated_one = img_data
                        used_engine = f"{im_model} (key #{idx + 1})"
                        break
                    if err:
                        errors.append(err)
                if generated_one:
                    break

        if generated_one:
            collected.append(generated_one)
        else:
            break

    err_summary = " | ".join(dict.fromkeys(errors))[:400] if not collected else ""
    return collected, used_engine, err_summary


def _extract_kling_video_info(payload):
    if not isinstance(payload, dict):
        return None, None
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    task_id = (
        data.get("task_id")
        or data.get("id")
        or payload.get("task_id")
        or payload.get("id")
    )
    video_url = data.get("video_url") or payload.get("video_url")
    if not video_url and isinstance(data.get("works"), list) and data["works"]:
        w0 = data["works"][0]
        if isinstance(w0, dict):
            video_url = (w0.get("resource") or {}).get("resource") or w0.get("url")
    return video_url, task_id


def create_kling_video_task(prompt_text, duration=5, aspect_ratio="16:9"):
    global global_kling_key_index
    keys = get_kling_api_keys()
    if not keys:
        return None, "کلید KLING_API_KEY تنظیم نشده است."

    url = f"{KLING_BASE_URL}{KLING_VIDEO_PATH}"
    body_obj = {
        "prompt": prompt_text,
        "settings": {
            "duration": int(duration),
            "aspect_ratio": aspect_ratio,
        },
    }
    raw_body = json.dumps(body_obj).encode("utf-8")
    errors = []

    for _ in range(len(keys)):
        idx = global_kling_key_index % len(keys)
        key = keys[idx]
        global_kling_key_index = (global_kling_key_index + 1) % len(keys)

        req = urllib.request.Request(
            url,
            data=raw_body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=VIDEO_REQUEST_TIMEOUT) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                video_url, task_id = _extract_kling_video_info(data)
                return {
                    "video_url": video_url,
                    "task_id": task_id,
                    "raw": data,
                    "key_index": idx + 1,
                }, ""
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")
            errors.append(f"key#{idx+1} ({e.code}): {err_body[:220]}")
        except Exception as e:
            errors.append(f"key#{idx+1}: {str(e)[:220]}")

    return None, " | ".join(errors)[:450]


def today_str():
    return datetime.date.today().isoformat()


def get_db():
    conn = sqlite3.connect("database.db", timeout=30, check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA busy_timeout=30000;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            phone TEXT PRIMARY KEY,
            name TEXT,
            text_count INT,
            image_count INT,
            last_login TEXT,
            is_vip INT DEFAULT 0,
            vip_expires TEXT DEFAULT '',
            daily_date TEXT DEFAULT '',
            daily_used INT DEFAULT 0,
            is_blocked INT DEFAULT 0
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            phone TEXT,
            title TEXT,
            created_at TEXT
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT,
            session_id TEXT,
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
            status TEXT
        )
    """)

    cursor.execute("PRAGMA table_info(users)")
    existing_cols = {row[1] for row in cursor.fetchall()}
    migrations = [
        ("is_vip", "INT DEFAULT 0"),
        ("vip_expires", "TEXT DEFAULT ''"),
        ("daily_date", "TEXT DEFAULT ''"),
        ("daily_used", "INT DEFAULT 0"),
        ("is_blocked", "INT DEFAULT 0"),
    ]
    for col_name, col_def in migrations:
        if col_name not in existing_cols:
            cursor.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")

    conn.commit()
    return conn


def get_user_quota_info(cursor, phone, name="کاربر"):
    now_date = today_str()
    cursor.execute(
        "SELECT name, text_count, image_count, is_vip, vip_expires, daily_date, daily_used, is_blocked FROM users WHERE phone = ?",
        (phone,),
    )
    row = cursor.fetchone()
    if not row:
        cursor.execute(
            "INSERT INTO users (phone, name, text_count, image_count, last_login, is_vip, vip_expires, daily_date, daily_used, is_blocked) VALUES (?, ?, 0, 0, ?, 0, '', ?, 0, 0)",
            (phone, name, str(datetime.datetime.now()), now_date),
        )
        is_vip, vip_expires, daily_used, text_count, image_count, is_blocked = 0, "", 0, 0, 0, 0
    else:
        db_name, text_count, image_count, is_vip, vip_expires, daily_date, daily_used, is_blocked = row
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
<title>هوش مصنوعی آرین | چت، تصویر و ویدیو Kling</title>
<meta name="description" content="سامانه هوش مصنوعی آرین برای چت هوشمند فارسی، تولید تصویر Gemini و ساخت ویدیو با Kling.">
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
<div class="pill">نسخه پرو • چت، تصویر Gemini و ویدیو Kling</div>
<h1>هوش مصنوعی آرین</h1>
<p>دستیار هوشمند فارسی با قابلیت مقایسه چند تصویر، کدنویسی، استودیوی تصویر Gemini و ساخت ویدیو با Kling</p>
<form action="/do-login" method="POST">
<input type="text" name="name" placeholder="نام و نام خانوادگی" required>
<input type="text" name="phone" placeholder="شماره تلفن (مثلا 09123456789)" required>
<button type="submit">ورود به سامانه هوش مصنوعی</button>
</form>
<div class="features">
<div class="feat">رایگان: ۵/روز</div>
<div class="feat">اشتراک: ۱۰/روز</div>
<div class="feat">Kling Video</div>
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
<title>هوش مصنوعی آرین | چت، تصویر و ویدیو Kling</title>
<meta name="description" content="چت هوشمند فارسی، تحلیل چند تصویر، استودیوی تصویر Gemini و استودیوی ویدیو Kling.">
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
<li><button type="button" class="menu-item" id="nav-video"><span>استودیوی ویدیو (Kling)</span></button></li>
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
<h2 style="margin-bottom:6px;font-size:19px;text-align:center;">استودیوی تولید تصویر Gemini (gemini-nano-banana-3)</h2>
<p style="color:var(--text-muted);margin-bottom:13px;font-size:13px;text-align:center;">پشتیبانی از google-genai Interactions + REST + SDK</p>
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
<button type="button" class="studio-btn" id="btn-make-image">ساخت و رندر تصویر با Gemini</button>
<button type="button" class="diag-btn" id="btn-diag-image">عیب‌یابی Gemini</button>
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
<h2 style="margin-bottom:6px;font-size:19px;text-align:center;">استودیوی ویدیو Kling</h2>
<p style="color:var(--text-muted);margin-bottom:13px;font-size:13px;text-align:center;">مسیر قابل تنظیم از طریق <code>KLING_VIDEO_PATH</code> با کلید <code>KLING_API_KEY</code></p>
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
<button type="button" class="studio-btn" id="btn-make-video">ساخت ویدیو با Kling</button>
<button type="button" class="diag-btn" id="btn-diag-video">عیب‌یابی Kling</button>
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

  var quotaState = {
    is_vip: false,
    daily_limit: 5,
    daily_used: 0,
    remaining: 5,
    is_blocked: false
  };

  var samplePrompts = [
    "یک کارگاه مدرن طراحی لباس با نورپردازی گرم و میز کار چوبی و پارچه‌های نفیس",
    "یک شهر آینده‌نگر با قطارهای معلق در شب و بازتاب نور در آب",
    "یک کیک شکلاتی حرفه‌ای روی میز سنگی با نور طبیعی پنجره",
    "یک نقاشی دیجیتال از کتابخانه‌ای باستانی با فانوس‌های درخشان و درختان کهن"
  ];

  function byId(id) { return document.getElementById(id); }
  function onClick(id, fn) { var el = byId(id); if (el) el.addEventListener("click", fn); }

  function showToast(msg) {
    var t = byId("toast");
    if (!t) return;
    t.textContent = msg;
    t.style.display = "block";
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function() { t.style.display = "none"; }, 2800);
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function savePrefs() {
    try {
      localStorage.setItem(PREF_KEY, JSON.stringify({
        lang: byId("resp-lang").value,
        mode: byId("ai-mode").value,
        temp: byId("temp-range").value,
        tokens: byId("tokens-range").value,
        customPrompt: byId("custom-sys-prompt").value,
        compact: document.body.classList.contains("compact"),
        light: document.body.classList.contains("light-theme")
      }));
    } catch (e) {}
  }

  function loadPrefs() {
    try {
      var raw = localStorage.getItem(PREF_KEY);
      if (!raw) return;
      var p = JSON.parse(raw);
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
    var txt = String(rawText || "");
    var parts = txt.split("```");
    var out = "";
    for (var i = 0; i < parts.length; i++) {
      if (i % 2 === 0) {
        out += escapeHtml(parts[i]).split(NL).join("<br>");
      } else {
        var block = parts[i];
        var firstNl = block.indexOf(NL);
        var lang = "code";
        var codeBody = block;
        if (firstNl !== -1) {
          lang = block.slice(0, firstNl).trim() || "code";
          codeBody = block.slice(firstNl + 1);
        }
        out += '<div class="code-block-wrap"><div class="code-block-head"><span>' + escapeHtml(lang) +
          '</span><button type="button" class="code-copy-btn" data-code="' +
          encodeURIComponent(codeBody) + '">کپی کد</button></div><pre>' +
          escapeHtml(codeBody) + '</pre></div>';
      }
    }
    return out;
  }

  function updateQuotaUI(info) {
    if (!info) return;
    var prevVip = quotaState.is_vip;
    quotaState.is_vip = !!info.is_vip;
    quotaState.is_blocked = !!info.is_blocked;
    quotaState.daily_limit = parseInt(info.daily_limit || 5, 10);
    quotaState.daily_used = parseInt(info.daily_used || 0, 10);
    quotaState.remaining = Math.max(0, parseInt(info.remaining !== undefined ? info.remaining : (quotaState.daily_limit - quotaState.daily_used), 10));

    var label = quotaState.is_blocked ? "مسدود" : (quotaState.is_vip ? "دارای اشتراک" : "طرح رایگان");
    byId("plan-title").textContent = label;

    var badge = byId("plan-badge");
    badge.textContent = quotaState.remaining + " از " + quotaState.daily_limit;
    badge.className = quotaState.is_vip ? "vip-badge" : "free-badge";
    badge.style.background = quotaState.is_blocked ? "#ef4444" : (quotaState.is_vip ? "#10b981" : "#6366f1");

    var chip = byId("header-plan-chip");
    chip.textContent = label + " • " + quotaState.remaining + " از " + quotaState.daily_limit;
    chip.className = "status-chip " + (quotaState.is_vip ? "vip" : "free");

    byId("quota-remaining").textContent = String(quotaState.remaining);
    byId("quota-limit").textContent = String(quotaState.daily_limit);
    byId("stat-today-used").textContent = String(quotaState.daily_used);
    byId("voice-status").textContent = quotaState.is_blocked
      ? "حساب شما موقتاً محدود شده است"
      : ("سهمیه باقی‌مانده امروز: " + quotaState.remaining + " از " + quotaState.daily_limit + " پیام");

    var pct = quotaState.daily_limit > 0 ? Math.max(0, Math.min(100, (quotaState.remaining / quotaState.daily_limit) * 100)) : 0;
    byId("quota-fill").style.width = pct + "%";

    if (!prevVip && quotaState.is_vip) {
      showToast("اشتراک شما فعال شد! سهمیه به ۱۰ از ۱۰ رسید.");
    }
  }

  function pollQuota(showMsg) {
    fetch("/api/quota", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone: userPhone, name: userName })
    })
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (d && d.status === "success" && d.quota) {
        updateQuotaUI(d.quota);
        byId("stat-texts").textContent = String(d.quota.text_count || 0);
        byId("stat-images").textContent = String(d.quota.image_count || 0);
        if (showMsg) showToast("وضعیت اشتراک بروزرسانی شد");
      }
    }).catch(function() {});
  }

  function growBox(el) {
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 130) + "px";
  }

  function openTab(name) {
    byId("chat-tab").classList.remove("active");
    byId("image-tab").classList.remove("active");
    byId("video-tab").classList.remove("active");
    byId("sub-tab").classList.remove("active");
    byId("nav-chat").classList.remove("active");
    byId("nav-image").classList.remove("active");
    byId("nav-video").classList.remove("active");
    byId("nav-sub").classList.remove("active");

    if (name === "chat") {
      byId("chat-tab").classList.add("active"); byId("nav-chat").classList.add("active");
      byId("current-title").textContent = "چت هوشمند و تحلیل";
    } else if (name === "image") {
      byId("image-tab").classList.add("active"); byId("nav-image").classList.add("active");
      byId("current-title").textContent = "استودیوی رندر تصویر Gemini";
    } else if (name === "video") {
      byId("video-tab").classList.add("active"); byId("nav-video").classList.add("active");
      byId("current-title").textContent = "استودیوی ویدیو Kling";
    } else if (name === "sub") {
      byId("sub-tab").classList.add("active"); byId("nav-sub").classList.add("active");
      byId("current-title").textContent = "خرید اشتراک و ارتقای سقف پیام";
    }
  }

  function renderThumbs() {
    var box = byId("preview-box");
    box.innerHTML = "";
    if (!imgsList.length) { box.classList.add("hidden"); return; }
    box.classList.remove("hidden");
    for (var i = 0; i < imgsList.length; i++) {
      (function(idx) {
        var d = document.createElement("div"); d.className = "preview-thumb";
        var im = document.createElement("img"); im.src = imgsList[idx];
        var b = document.createElement("button"); b.type = "button"; b.className = "remove-btn"; b.textContent = "✕";
        b.addEventListener("click", function() { imgsList.splice(idx, 1); renderThumbs(); });
        d.appendChild(im); d.appendChild(b); box.appendChild(d);
      })(i);
    }
  }

  function compressImg(dataUrl, cb) {
    var im = new Image();
    im.onload = function() {
      var maxS = 1024, w = im.width, h = im.height;
      if (w > maxS || h > maxS) {
        if (w > h) { h = Math.round((h * maxS) / w); w = maxS; }
        else { w = Math.round((w * maxS) / h); h = maxS; }
      }
      var cv = document.createElement("canvas"); cv.width = w; cv.height = h;
      cv.getContext("2d").drawImage(im, 0, 0, w, h);
      cb(cv.toDataURL("image/jpeg", 0.78));
    };
    im.src = dataUrl;
  }

  function addUserMsg(box, txt, imgArr) {
    var w = document.createElement("div"); w.className = "msg-wrapper user";
    var m = document.createElement("div"); m.className = "msg user-msg";
    var html = escapeHtml(txt).split(NL).join("<br>");
    if (imgArr && imgArr.length) {
      html += '<div class="msg-images">' + imgArr.map(function(s) { return '<img src="' + s + '" alt="تصویر پیوست">'; }).join("") + '</div>';
    }
    m.innerHTML = html; w.appendChild(m); box.appendChild(w);
  }

  function addBotMsg(box, txt) {
    var w = document.createElement("div"); w.className = "msg-wrapper bot";
    var m = document.createElement("div"); m.className = "msg bot-msg";
    m.innerHTML = formatBotHtml(txt);
    m.querySelectorAll(".code-copy-btn").forEach(function(btn) {
      btn.addEventListener("click", function() {
        var code = decodeURIComponent(btn.getAttribute("data-code") || "");
        if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(code).catch(function(){});
        showToast("کد کپی شد");
      });
    });
    lastReplyPlain = String(m.innerText || "").split("کلید ")[0].trim();
    var act = document.createElement("div"); act.className = "msg-actions";
    var cp = document.createElement("button"); cp.type = "button"; cp.textContent = "کپی";
    cp.addEventListener("click", function() {
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(lastReplyPlain).catch(function() {});
      showToast("پاسخ کپی شد");
    });
    var sp = document.createElement("button"); sp.type = "button"; sp.textContent = "خواندن";
    sp.addEventListener("click", function() {
      if ("speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        var u = new SpeechSynthesisUtterance(lastReplyPlain); u.lang = "fa-IR";
        window.speechSynthesis.speak(u);
      }
    });
    var pn = document.createElement("button"); pn.type = "button"; pn.textContent = "پین";
    pn.addEventListener("click", function() {
      byId("pinned-text").textContent = "پیام پین‌شده: " + lastReplyPlain;
      byId("pinned-bar").classList.remove("hidden");
    });
    act.appendChild(cp); act.appendChild(sp); act.appendChild(pn);
    w.appendChild(m); w.appendChild(act); box.appendChild(w);
  }

  function renderSessionList(arr) {
    var list = byId("sessions-list"); list.innerHTML = "";
    for (var i = 0; i < arr.length; i++) {
      (function(s) {
        var row = document.createElement("div");
        row.className = "session-item" + (s.id === sessionId ? " active" : "");
        var sp = document.createElement("span"); sp.className = "session-title"; sp.textContent = s.title;
        sp.addEventListener("click", function() { sessionId = s.id; openTab("chat"); syncSessions(); });
        var acts = document.createElement("div"); acts.className = "session-actions";
        var dl = document.createElement("button"); dl.type = "button"; dl.className = "mini-act"; dl.textContent = "✕";
        dl.addEventListener("click", function(ev) {
          ev.stopPropagation();
          fetch("/api/sessions/delete", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ phone: userPhone, session_id: s.id })
          }).then(function() { if (sessionId === s.id) sessionId = "default"; syncSessions(); }).catch(function() {});
        });
        acts.appendChild(dl); row.appendChild(sp); row.appendChild(acts); list.appendChild(row);
      })(arr[i]);
    }
  }

  function syncHistory() {
    fetch("/api/get_history", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone: userPhone, session_id: sessionId })
    }).then(function(r) { return r.json(); }).then(function(d) {
      var box = byId("chat-box");
      if (box && d && d.status === "success" && d.history && d.history.length > 0) {
        box.innerHTML = "";
        for (var i = 0; i < d.history.length; i++) {
          if (d.history[i].role === "user") addUserMsg(box, d.history[i].content, []);
          else addBotMsg(box, d.history[i].content);
        }
        box.scrollTop = box.scrollHeight;
      }
    }).catch(function() {});
  }

  function syncSessions() {
    fetch("/api/sessions", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone: userPhone })
    }).then(function(r) { return r.json(); }).then(function(d) {
      if (d && d.sessions && d.sessions.length > 0) {
        renderSessionList(d.sessions);
      }
      syncHistory();
    }).catch(function() {});
  }

  function sendChat(overrideText) {
    var ta = byId("user-msg");
    var box = byId("chat-box");
    var txt = typeof overrideText === "string" ? overrideText.trim() : String((ta && ta.value) || "").trim();
    if (!txt && !imgsList.length) { showToast("متن یا تصویری وارد کنید"); return; }
    if (quotaState.is_blocked) { showToast("حساب شما مسدود شده است"); return; }
    if (quotaState.remaining <= 0) { showToast("سقف امروز تمام شد"); openTab("sub"); return; }

    var wb = byId("welcome-box"); if (wb) wb.remove();
    var curImgs = imgsList.slice();
    addUserMsg(box, txt, curImgs);
    if (typeof overrideText !== "string") { ta.value = ""; ta.style.height = "43px"; imgsList = []; renderThumbs(); }
    if (txt) lastUserPrompt = txt;

    var tid = "t-" + Date.now();
    box.innerHTML += '<div id="' + tid + '" class="msg-wrapper bot"><div class="msg bot-msg">در حال پردازش...</div></div>';
    box.scrollTop = box.scrollHeight;

    fetch("/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        phone: userPhone, name: userName, session_id: sessionId, message: txt, images: curImgs,
        mode: byId("ai-mode").value, lang: byId("resp-lang").value,
        temperature: parseFloat(byId("temp-range").value || "0.7"),
        max_tokens: parseInt(byId("tokens-range").value || "2048", 10),
        custom_prompt: String((byId("custom-sys-prompt") || {}).value || "").trim()
      })
    }).then(function(r) { return r.json(); }).then(function(d) {
      var te = byId(tid); if (te) te.remove();
      if (d && d.quota) updateQuotaUI(d.quota);
      if (d && d.status === "success") {
        addBotMsg(box, d.reply);
        byId("stat-texts").textContent = String(parseInt(byId("stat-texts").textContent || "0", 10) + 1);
        box.scrollTop = box.scrollHeight;
        syncSessions();
      } else {
        box.innerHTML += '<div class="msg-wrapper bot"><div class="msg bot-msg" style="color:#f87171;">' + escapeHtml((d && d.message) || "خطا") + '</div></div>';
      }
    }).catch(function() {
      var te = byId(tid); if (te) te.remove();
      box.innerHTML += '<div class="msg-wrapper bot"><div class="msg bot-msg" style="color:#f87171;">خطا در ارتباط با سرور.</div></div>';
    });
  }

  onClick("nav-chat", function() { openTab("chat"); });
  onClick("nav-image", function() { openTab("image"); });
  onClick("nav-video", function() { openTab("video"); });
  onClick("nav-sub", function() { openTab("sub"); });
  onClick("header-plan-chip", function() { openTab("sub"); });
  onClick("btn-go-sub", function() { openTab("sub"); });
  onClick("btn-refresh-quota", function() { pollQuota(true); });
  onClick("btn-compact", function() { document.body.classList.toggle("compact"); savePrefs(); showToast("حالت نمایش تغییر کرد"); });
  onClick("btn-copy-card", function() { if (navigator.clipboard) navigator.clipboard.writeText(CARD_NO).catch(function(){}); showToast("شماره کارت کپی شد"); });
  onClick("btn-copy-rubika", function() { if (navigator.clipboard) navigator.clipboard.writeText(RUBIKA_HANDLE).catch(function(){}); showToast("آیدی روبیکا کپی شد"); });
  onClick("btn-submit-sub", function() {
    fetch("/api/subscription/request", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone: userPhone, name: userName, note: String((byId("sub-note") || {}).value || "").trim() })
    }).then(function(r) { return r.json(); }).then(function(d) {
      if (d && d.status === "success") {
        byId("sub-status-msg").textContent = "درخواست ثبت شد. رسید را در روبیکا به @Aryanyasin13911394 ارسال کنید.";
        pollQuota(false);
      }
    });
  });

  onClick("btn-new-chat", function() {
    sessionId = "chat-" + Date.now();
    openTab("chat");
    byId("chat-box").innerHTML = '<div class="welcome-box" id="welcome-box"><h2>گفتگوی جدید</h2></div>';
    fetch("/api/sessions/create", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone: userPhone, session_id: sessionId, title: "گفتگوی جدید" })
    }).then(function() { syncSessions(); }).catch(function() {});
  });

  onClick("btn-clear-history", function() {
    fetch("/api/clear_history", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone: userPhone, session_id: sessionId })
    }).then(function() { byId("chat-box").innerHTML = ""; }).catch(function() {});
  });

  onClick("btn-export-txt", function() {
    var lines = [];
    document.querySelectorAll("#chat-box .msg-wrapper").forEach(function(w) {
      lines.push((w.classList.contains("user") ? "کاربر" : "آرین") + ": " + w.querySelector(".msg").innerText.trim());
    });
    if (!lines.length) return;
    var b = new Blob([lines.join(NL + NL)], { type: "text/plain;charset=utf-8" });
    var a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = "arian-chat.txt"; a.click();
  });

  onClick("btn-export-json", function() {
    var items = [];
    document.querySelectorAll("#chat-box .msg-wrapper").forEach(function(w) {
      items.push({ role: w.classList.contains("user") ? "user" : "assistant", text: w.querySelector(".msg").innerText.trim() });
    });
    if (!items.length) return;
    var b = new Blob([JSON.stringify({ user: userName, messages: items }, null, 2)], { type: "application/json;charset=utf-8" });
    var a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = "arian-chat.json"; a.click();
  });

  onClick("btn-logout", function() { window.location.href = "/"; });
  onClick("btn-regen", function() { if (lastUserPrompt) sendChat(lastUserPrompt); });
  onClick("btn-share", function() { if (navigator.clipboard) navigator.clipboard.writeText(lastReplyPlain || location.href).catch(function(){}); showToast("کپی شد"); });
  onClick("btn-theme", function() {
    document.body.classList.toggle("light-theme");
    byId("theme-icon").textContent = document.body.classList.contains("light-theme") ? "🌙" : "☀️";
    savePrefs();
  });
  onClick("btn-unpin", function() { byId("pinned-bar").classList.add("hidden"); });
  onClick("btn-stop-speech", function() { if ("speechSynthesis" in window) speechSynthesis.cancel(); });
  onClick("btn-clear-draft", function() { byId("user-msg").value = ""; growBox(byId("user-msg")); });
  onClick("btn-attach", function() { byId("file-input").click(); });
  onClick("btn-send", function() { sendChat(); });

  onClick("btn-cam-open", function() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;
    byId("camera-modal").style.display = "flex";
    navigator.mediaDevices.getUserMedia({ video: true, audio: false }).then(function(st) {
      camStream = st; byId("camera-stream").srcObject = st;
    }).catch(function() { byId("camera-modal").style.display = "none"; });
  });
  onClick("btn-cam-close", function() { if (camStream) camStream.getTracks().forEach(function(t){t.stop();}); byId("camera-modal").style.display = "none"; });
  onClick("btn-cam-capture", function() {
    var v = byId("camera-stream"), cv = document.createElement("canvas");
    cv.width = v.videoWidth || 640; cv.height = v.videoHeight || 480;
    cv.getContext("2d").drawImage(v, 0, 0, cv.width, cv.height);
    compressImg(cv.toDataURL("image/jpeg", 0.8), function(c) { imgsList.push(c); renderThumbs(); });
    if (camStream) camStream.getTracks().forEach(function(t){t.stop();}); byId("camera-modal").style.display = "none";
  });

  onClick("mic-btn", function() {
    var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) { showToast("تایپ صوتی پشتیبانی نمی‌شود"); return; }
    if (recording && rec) { try { rec.stop(); } catch (e) {} recording = false; byId("mic-btn").classList.remove("recording"); return; }
    rec = new SR(); rec.lang = "fa-IR"; rec.interimResults = true;
    var base = byId("user-msg").value;
    rec.onstart = function() { recording = true; byId("mic-btn").classList.add("recording"); };
    rec.onresult = function(ev) {
      var ft = "", it = "";
      for (var i = ev.resultIndex; i < ev.results.length; i++) {
        if (ev.results[i].isFinal) ft += ev.results[i][0].transcript + " "; else it += ev.results[i][0].transcript;
      }
      byId("user-msg").value = ((base ? base + " " : "") + ft + it).trim();
      growBox(byId("user-msg"));
    };
    rec.onend = function() { recording = false; byId("mic-btn").classList.remove("recording"); };
    rec.start();
  });

  onClick("btn-random-prompt", function() { byId("img-prompt").value = samplePrompts[Math.floor(Math.random() * samplePrompts.length)]; });
  onClick("btn-clear-gallery", function() { byId("image-gallery").innerHTML = ""; });

  onClick("btn-diag-image", function() {
    var box = byId("diag-box");
    box.style.display = "block";
    box.textContent = "Checking Gemini image config...";
    fetch("/api/image/diag")
      .then(function(r) { return r.json(); })
      .then(function(d) { box.textContent = JSON.stringify(d, null, 2); })
      .catch(function() { box.textContent = "Error checking /api/image/diag"; });
  });

  onClick("btn-make-image", function() {
    var pr = String((byId("img-prompt") || {}).value || "").trim();
    if (!pr) { showToast("ایده تصویر را بنویسید"); return; }
    var neg = String((byId("img-neg-prompt") || {}).value || "").trim();
    var flt = String((byId("img-filter") || {}).value || "").trim();
    var sz = String((byId("img-size") || {}).value || "1K");
    var cnt = parseInt((byId("img-count") || {}).value || "1", 10) || 1;
    var res = byId("image-result");
    var startedAt = Date.now();
    res.innerHTML = "<p style='color:var(--text-muted);grid-column:1/-1;'>در حال ساخت تصویر با Gemini...</p>";
    fetch("/api/image", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt: pr, negative_prompt: neg,
        style: imgStyle + (flt ? ", " + flt : ""),
        aspect_ratio: imgRatio, image_size: sz, count: cnt, phone: userPhone
      })
    }).then(function(r) { return r.json(); }).then(function(d) {
      if (d && d.status === "success" && d.images && d.images.length) {
        var secs = ((Date.now() - startedAt) / 1000).toFixed(1);
        res.innerHTML = "";
        d.images.forEach(function(url, idx) {
          var card = document.createElement("div"); card.className = "img-card-item";
          var im = document.createElement("img"); im.src = url; im.alt = "تصویر Gemini";
          var acts = document.createElement("div"); acts.className = "img-card-actions";
          var dl = document.createElement("a"); dl.href = url; dl.download = "arian-gemini-" + (idx + 1) + ".png"; dl.className = "download-img-btn"; dl.textContent = "دانلود";
          var toChat = document.createElement("button"); toChat.type = "button"; toChat.className = "send-to-chat-btn"; toChat.textContent = "ارسال به چت";
          toChat.addEventListener("click", function() {
            imgsList = [url]; renderThumbs(); openTab("chat"); showToast("تصویر به چت منتقل شد");
          });
          acts.appendChild(dl); acts.appendChild(toChat);
          card.appendChild(im); card.appendChild(acts);
          res.appendChild(card);

          var th = document.createElement("img"); th.src = url;
          th.addEventListener("click", function() {
            res.innerHTML = "";
            var big = document.createElement("div"); big.className = "img-card-item"; big.style.gridColumn = "1/-1";
            var bigIm = document.createElement("img"); bigIm.src = url;
            big.appendChild(bigIm); res.appendChild(big);
          });
          byId("image-gallery").prepend(th);
        });
        byId("stat-images").textContent = String(parseInt(byId("stat-images").textContent || "0", 10) + d.images.length);
        showToast("آماده شد در " + secs + "s (" + (d.engine || "gemini") + ")");
      } else {
        res.innerHTML = "<p style='color:#f87171;grid-column:1/-1;line-height:1.8;'>خطای Gemini: " + escapeHtml((d && d.message) || "تصویری تولید نشد") + "</p>";
      }
    }).catch(function() {
      res.innerHTML = "<p style='color:#f87171;grid-column:1/-1;'>خطا در ارتباط با سرور.</p>";
    });
  });

  onClick("btn-diag-video", function() {
    var box = byId("vid-diag-box");
    box.style.display = "block";
    box.textContent = "Checking Kling config...";
    fetch("/api/video/diag")
      .then(function(r) { return r.json(); })
      .then(function(d) { box.textContent = JSON.stringify(d, null, 2); })
      .catch(function() { box.textContent = "Error checking /api/video/diag"; });
  });

  onClick("btn-make-video", function() {
    var pr = String((byId("vid-prompt") || {}).value || "").trim();
    if (!pr) { showToast("توضیح ویدیو را بنویسید"); return; }
    var dur = parseInt((byId("vid-duration") || {}).value || "5", 10) || 5;
    var rat = String((byId("vid-ratio") || {}).value || "16:9");
    var res = byId("video-result");
    res.innerHTML = "<p style='color:var(--text-muted);'>در حال ارسال درخواست به Kling...</p>";

    fetch("/api/video", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt: pr, duration: dur, aspect_ratio: rat, phone: userPhone })
    })
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (!d || d.status !== "success") {
        res.innerHTML = "<p style='color:#f87171;line-height:1.8;'>خطای Kling: " + escapeHtml((d && d.message) || "خطا در ساخت ویدیو") + "</p>";
        return;
      }
      var html = "";
      if (d.video_url) {
        html += '<div class="img-card-item"><video src="' + escapeHtml(d.video_url) + '" controls style="width:100%;border-radius:10px;"></video>' +
                '<div class="img-card-actions"><a class="download-img-btn" href="' + escapeHtml(d.video_url) + '" download="kling.mp4">دانلود ویدیو</a></div></div>';
      }
      if (d.task_id) {
        html += '<div style="margin-top:10px;color:#34d399;font-size:13px;">تسک ثبت شد. Task ID: <code dir="ltr">' + escapeHtml(d.task_id) + '</code></div>';
      }
      if (d.raw) {
        html += '<pre class="diag-box" style="display:block;">' + escapeHtml(JSON.stringify(d.raw, null, 2)) + '</pre>';
      }
      res.innerHTML = html;
      showToast("درخواست Kling ثبت شد");
    })
    .catch(function() {
      res.innerHTML = "<p style='color:#f87171;'>خطا در ارتباط با سرور.</p>";
    });
  });

  document.querySelectorAll(".prompt-chip").forEach(function(c) {
    c.addEventListener("click", function() { byId("user-msg").value = c.getAttribute("data-prompt") || ""; growBox(byId("user-msg")); });
  });
  document.querySelectorAll("#style-pills .style-pill").forEach(function(p) {
    p.addEventListener("click", function() {
      document.querySelectorAll("#style-pills .style-pill").forEach(function(x){x.classList.remove("active");});
      p.classList.add("active"); imgStyle = p.getAttribute("data-style");
    });
  });
  document.querySelectorAll("#ratio-pills .style-pill").forEach(function(p) {
    p.addEventListener("click", function() {
      document.querySelectorAll("#ratio-pills .style-pill").forEach(function(x){x.classList.remove("active");});
      p.classList.add("active"); imgRatio = p.getAttribute("data-ratio") || "1:1";
    });
  });
  byId("temp-range").addEventListener("input", function() { byId("temp-val").textContent = this.value; savePrefs(); });
  byId("tokens-range").addEventListener("input", function() { byId("tokens-val").textContent = this.value; savePrefs(); });
  byId("resp-lang").addEventListener("change", savePrefs);
  byId("ai-mode").addEventListener("change", savePrefs);
  byId("custom-sys-prompt").addEventListener("input", savePrefs);
  byId("chat-search").addEventListener("input", function() {
    var s = String(this.value || "").trim().toLowerCase();
    document.querySelectorAll("#chat-box .msg-wrapper").forEach(function(w) {
      w.classList.toggle("hidden", !!s && w.innerText.toLowerCase().indexOf(s) === -1);
    });
  });
  byId("user-msg").addEventListener("input", function() { growBox(this); });
  byId("user-msg").addEventListener("keydown", function(e) { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendChat(); } });
  byId("file-input").addEventListener("change", function() {
    var files = this.files || [];
    for (var i = 0; i < files.length; i++) {
      (function(f) {
        if (!f.type || f.type.indexOf("image/") !== 0) return;
        var rd = new FileReader();
        rd.onload = function(ev) { compressImg(ev.target.result, function(c) { imgsList.push(c); renderThumbs(); }); };
        rd.readAsDataURL(f);
      })(files[i]);
    }
    this.value = "";
  });

  loadPrefs();
  byId("display-name").textContent = userName;
  renderSessionList([{ id: "default", title: "گفتگوی اول" }]);
  fetch("/api/login", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: userName, phone: userPhone })
  }).then(function(r) { return r.json(); }).then(function(d) {
    if (d) {
      byId("stat-texts").textContent = String(d.text_count || 0);
      byId("stat-images").textContent = String(d.image_count || 0);
      if (d.quota) updateQuotaUI(d.quota);
    }
    syncSessions();
  }).catch(function() {});

  setInterval(function() { pollQuota(false); }, 5000);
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
    body = f"""User-agent: *
Allow: /
Disallow: /admin
Disallow: /admin1
Disallow: /api/
Sitemap: {base_url}/sitemap.xml
"""
    resp = make_response(body)
    resp.headers["Content-Type"] = "text/plain; charset=utf-8"
    return resp


@app.route("/sitemap.xml")
def sitemap_xml():
    base_url = request.host_url.rstrip("/")
    today = today_str()
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="[http://www.sitemaps.org/schemas/sitemap/0.9](http://www.sitemaps.org/schemas/sitemap/0.9)">
  <url><loc>{base_url}/</loc><lastmod>{today}</lastmod><priority>1.0</priority></url>
  <url><loc>{base_url}/app</loc><lastmod>{today}</lastmod><priority>0.8</priority></url>
</urlset>"""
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
        rem = int(rec["locked_until"] - now)
        return jsonify({"status": "error", "message": f"تلاش زیاد است. {rem} ثانیه دیگر تلاش کنید."}), 429

    data = request.json or {}
    pin = str(data.get("pin") or "").strip()
    if pin != ADMIN_PIN:
        fails = (rec.get("fails", 0) if rec else 0) + 1
        locked_until = now + ADMIN_LOCK_SECONDS if fails >= ADMIN_MAX_FAILS else 0
        ADMIN_FAILED_ATTEMPTS[ip] = {"fails": fails, "locked_until": locked_until}
        msg = "رمز عبور نادرست است." if not locked_until else "به دلیل تلاش‌های زیاد، پنل موقتاً قفل شد."
        return jsonify({"status": "error", "message": msg}), 401

    ADMIN_FAILED_ATTEMPTS.pop(ip, None)
    resp = make_response(jsonify({"status": "success"}))
    resp.set_cookie(
        ADMIN_COOKIE_NAME,
        make_admin_token(),
        httponly=True,
        samesite="Lax",
        path="/",
        max_age=60 * 60 * 12,
    )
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
    try:
        conn = get_db()
        cursor = conn.cursor()
        quota = get_user_quota_info(cursor, phone, name)
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "quota": quota})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/admin/dashboard", methods=["POST"])
def admin_dashboard():
    if not is_admin_authenticated(request):
        return jsonify({"status": "error", "message": "ابتدا وارد پنل شوید."}), 401
    try:
        conn = get_db()
        cursor = conn.cursor()
        now_date = today_str()
        cursor.execute(
            "SELECT phone, name, text_count, image_count, is_vip, vip_expires, daily_date, daily_used, is_blocked FROM users ORDER BY last_login DESC"
        )
        users = []
        for r in cursor.fetchall():
            phone, name, t_cnt, i_cnt, is_vip, exp, d_date, d_used, is_blk = r
            users.append({
                "phone": phone or "",
                "name": name or "کاربر",
                "text_count": t_cnt or 0,
                "image_count": i_cnt or 0,
                "is_vip": int(is_vip or 0) == 1,
                "vip_expires": exp or "",
                "daily_used": int(d_used or 0) if d_date == now_date else 0,
                "is_blocked": int(is_blk or 0) == 1,
            })

        cursor.execute(
            "SELECT id, phone, name, tracking_note, created_at, status FROM subscription_requests ORDER BY id DESC LIMIT 50"
        )
        reqs = [{
            "id": r[0], "phone": r[1] or "", "name": r[2] or "",
            "tracking_note": r[3] or "", "created_at": r[4] or "", "status": r[5] or "pending",
        } for r in cursor.fetchall()]
        conn.close()
        return jsonify({"status": "success", "users": users, "requests": reqs})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/admin/set_vip", methods=["POST"])
def admin_set_vip():
    if not is_admin_authenticated(request):
        return jsonify({"status": "error", "message": "دسترسی غیرمجاز"}), 401
    data = request.json or {}
    phone = str(data.get("phone") or "").strip()
    name = str(data.get("name") or "کاربر").strip() or "کاربر"
    enable = 1 if int(data.get("is_vip") or 0) == 1 else 0
    days = max(1, min(365, int(data.get("days") or 30)))
    reset_daily = bool(data.get("reset_daily"))
    req_id = data.get("req_id")
    if not phone:
        return jsonify({"status": "error", "message": "شماره تلفن الزامی است"})

    try:
        conn = get_db()
        cursor = conn.cursor()
        get_user_quota_info(cursor, phone, name)
        if enable == 1:
            exp_date = (datetime.date.today() + datetime.timedelta(days=days)).isoformat()
            if reset_daily:
                cursor.execute(
                    "UPDATE users SET is_vip = 1, vip_expires = ?, daily_date = ?, daily_used = 0 WHERE phone = ?",
                    (exp_date, today_str(), phone),
                )
            else:
                cursor.execute("UPDATE users SET is_vip = 1, vip_expires = ? WHERE phone = ?", (exp_date, phone))
            if req_id:
                cursor.execute("UPDATE subscription_requests SET status = 'approved' WHERE id = ?", (req_id,))
            else:
                cursor.execute("UPDATE subscription_requests SET status = 'approved' WHERE phone = ? AND status = 'pending'", (phone,))
            msg = f"اشتراک ({days} روزه - ۱۰/۱۰) برای {phone} فعال شد."
        else:
            cursor.execute("UPDATE users SET is_vip = 0, vip_expires = '' WHERE phone = ?", (phone,))
            msg = f"وضعیت {phone} به طرح رایگان (۵/۵) تغییر یافت."
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": msg})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/admin/reset_daily", methods=["POST"])
def admin_reset_daily():
    if not is_admin_authenticated(request):
        return jsonify({"status": "error", "message": "دسترسی غیرمجاز"}), 401
    phone = str((request.json or {}).get("phone") or "").strip()
    if not phone:
        return jsonify({"status": "error", "message": "شماره تلفن الزامی است"})
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET daily_date = ?, daily_used = 0 WHERE phone = ?", (today_str(), phone))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": f"مصرف امروز {phone} ریست شد."})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/admin/toggle_block", methods=["POST"])
def admin_toggle_block():
    if not is_admin_authenticated(request):
        return jsonify({"status": "error", "message": "دسترسی غیرمجاز"}), 401
    data = request.json or {}
    phone = str(data.get("phone") or "").strip()
    block_val = 1 if int(data.get("block") or 0) == 1 else 0
    if not phone:
        return jsonify({"status": "error", "message": "شماره تلفن الزامی است"})
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET is_blocked = ? WHERE phone = ?", (block_val, phone))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": "وضعیت مسدودیت تغییر کرد."})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/admin/reject_request", methods=["POST"])
def admin_reject_request():
    if not is_admin_authenticated(request):
        return jsonify({"status": "error", "message": "دسترسی غیرمجاز"}), 401
    req_id = (request.json or {}).get("req_id")
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("UPDATE subscription_requests SET status = 'rejected' WHERE id = ?", (req_id,))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": "درخواست رد شد."})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/login", methods=["POST"])
def login():
    data = request.json or {}
    name = (data.get("name") or "").strip() or "کاربر"
    phone = (data.get("phone") or "").strip() or "09000000000"
    try:
        conn = get_db()
        cursor = conn.cursor()
        quota = get_user_quota_info(cursor, phone, name)
        cursor.execute("SELECT id FROM sessions WHERE phone = ? LIMIT 1", (phone,))
        if not cursor.fetchone():
            cursor.execute(
                "INSERT INTO sessions (id, phone, title, created_at) VALUES (?, ?, ?, ?)",
                ("default", phone, "گفتگوی اول", str(datetime.datetime.now())),
            )
        conn.commit()
        conn.close()
        return jsonify({
            "status": "success", "name": name,
            "text_count": quota["text_count"], "image_count": quota["image_count"], "quota": quota,
        })
    except Exception:
        return jsonify({"status": "success", "name": name, "text_count": 0, "image_count": 0})


@app.route("/api/subscription/request", methods=["POST"])
def subscription_request():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    name = (data.get("name") or "").strip() or "کاربر"
    note = (data.get("note") or "").strip()[:120]
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO subscription_requests (phone, name, tracking_note, created_at, status) VALUES (?, ?, ?, ?, 'pending')",
            (phone, name, note, str(datetime.datetime.now())),
        )
        conn.commit()
        conn.close()
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/sessions", methods=["POST"])
def list_sessions():
    phone = (request.json or {}).get("phone")
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT id, title FROM sessions WHERE phone = ? ORDER BY created_at DESC", (phone,))
        rows = cursor.fetchall()
        conn.close()
        return jsonify({"status": "success", "sessions": [{"id": r[0], "title": r[1]} for r in rows]})
    except Exception:
        return jsonify({"status": "success", "sessions": []})


@app.route("/api/sessions/create", methods=["POST"])
def create_session_api():
    data = request.json or {}
    phone = data.get("phone")
    sid = data.get("session_id") or f"chat-{int(datetime.datetime.now().timestamp())}"
    title = (data.get("title") or "گفتگوی جدید").strip()
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("INSERT OR IGNORE INTO sessions (id, phone, title, created_at) VALUES (?, ?, ?, ?)", (sid, phone, title, str(datetime.datetime.now())))
        conn.commit()
        conn.close()
    except Exception:
        pass
    return jsonify({"status": "success", "session_id": sid})


@app.route("/api/sessions/delete", methods=["POST"])
def delete_session_api():
    data = request.json or {}
    phone, sid = data.get("phone"), data.get("session_id")
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM chat_history WHERE phone = ? AND session_id = ?", (phone, sid))
        if sid != "default":
            cursor.execute("DELETE FROM sessions WHERE phone = ? AND id = ?", (phone, sid))
        conn.commit()
        conn.close()
    except Exception:
        pass
    return jsonify({"status": "success"})


@app.route("/api/get_history", methods=["POST"])
def get_history():
    data = request.json or {}
    phone, sid = data.get("phone"), data.get("session_id") or "default"
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT role, content FROM chat_history WHERE phone = ? AND session_id = ? ORDER BY id ASC", (phone, sid))
        rows = cursor.fetchall()
        conn.close()
        return jsonify({"status": "success", "history": [{"role": r[0], "content": r[1]} for r in rows]})
    except Exception:
        return jsonify({"status": "success", "history": []})


@app.route("/api/clear_history", methods=["POST"])
def clear_history():
    data = request.json or {}
    phone, sid = data.get("phone"), data.get("session_id") or "default"
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM chat_history WHERE phone = ? AND session_id = ?", (phone, sid))
        conn.commit()
        conn.close()
    except Exception:
        pass
    return jsonify({"status": "success"})


@app.route("/api/chat", methods=["POST"])
def chat_api():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    name = (data.get("name") or "").strip() or "کاربر"
    sid = data.get("session_id") or "default"
    message = (data.get("message") or "").strip()
    mode = data.get("mode", "general")
    lang = data.get("lang", "fa")
    temperature = data.get("temperature", 0.7)
    max_tokens = data.get("max_tokens", 2048)
    custom_prompt = (data.get("custom_prompt") or "").strip()[:400]
    imgs_base64 = data.get("images") or []

    try:
        conn = get_db()
        cursor = conn.cursor()
        quota = get_user_quota_info(cursor, phone, name)
        if quota["is_blocked"]:
            conn.commit(); conn.close()
            return jsonify({"status": "error", "limit_reached": True, "message": "حساب مسدود است.", "quota": quota})
        if quota["remaining"] <= 0:
            conn.commit(); conn.close()
            return jsonify({"status": "error", "limit_reached": True, "message": "سقف امروز تمام شد.", "quota": quota})

        cursor.execute("SELECT role, content FROM chat_history WHERE phone = ? AND session_id = ? ORDER BY id ASC", (phone, sid))
        rows = cursor.fetchall()
        gemini_history = [{"role": ("user" if r[0] == "user" else "model"), "parts": [r[1].split("<small")[0]]} for r in rows[-16:]]

        pil_images = []
        for img_b64 in imgs_base64:
            if not img_b64:
                continue
            encoded = img_b64.split(",", 1)[1] if "," in img_b64 else img_b64
            pil_images.append(Image.open(io.BytesIO(base64.b64decode(encoded))))

        if not message and pil_images:
            message = "این تصاویر را تحلیل کن و توضیح بده:"

        reply = get_gemini_model_and_chat(
            gemini_history, message, pil_images,
            mode=mode, temperature=temperature, max_tokens=max_tokens, custom_prompt=custom_prompt, lang=lang,
        ) or "⚠️ پاسخی دریافت نشد."

        cursor.execute("INSERT INTO chat_history (phone, session_id, role, content, timestamp) VALUES (?, ?, 'user', ?, ?)", (phone, sid, message, str(datetime.datetime.now())))
        cursor.execute("INSERT INTO chat_history (phone, session_id, role, content, timestamp) VALUES (?, ?, 'assistant', ?, ?)", (phone, sid, reply, str(datetime.datetime.now())))
        cursor.execute("UPDATE users SET text_count = text_count + 1, daily_date = ?, daily_used = ? WHERE phone = ?", (today_str(), quota["daily_used"] + 1, phone))
        updated_quota = get_user_quota_info(cursor, phone, name)
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "reply": reply, "quota": updated_quota})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/image/diag")
def image_diag():
    img_keys = get_image_api_keys()
    has_key = any(bool(k) for k in img_keys)
    return jsonify({
        "status": "ok",
        "image_keys_count": len(img_keys) if has_key else 0,
        "configured_image_model": GEMINI_IMAGE_MODEL,
        "interactions_sdk_available": genai_new is not None,
        "timeout_seconds": IMAGE_REQUEST_TIMEOUT,
        "candidates": list(dict.fromkeys([m for m in GEMINI_IMAGE_CANDIDATES if m])),
        "env_sources_present": {
            "GEMINI_IMAGE_API_KEY": bool(os.environ.get("GEMINI_IMAGE_API_KEY")),
            "GEMINI_IMAGE_KEY": bool(os.environ.get("GEMINI_IMAGE_KEY")),
            "GEMINI_API_KEY": bool(os.environ.get("GEMINI_API_KEY")),
        },
    })


@app.route("/api/image", methods=["POST"])
def generate_image():
    data = request.get_json(silent=True) or {}
    prompt = (data.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"status": "error", "message": "متن توضیح تصویر خالی است."}), 400

    neg_prompt = (data.get("negative_prompt") or "").strip()
    style = data.get("style", "photorealistic, ultra detailed, 8k")
    aspect_ratio = (data.get("aspect_ratio") or "1:1").strip()
    image_size = (data.get("image_size") or "1K").strip()
    count = max(1, min(2, int(data.get("count") or 1)))
    phone = data.get("phone")

    try:
        base_prompt = prompt
        try:
            reply = get_gemini_model_and_chat([], f"Translate into concise English image prompt: {prompt}")
            if reply:
                base_prompt = reply.split("<small")[0].strip() or prompt
        except Exception:
            base_prompt = prompt

        base_p = f"{base_prompt}, {style}"
        if neg_prompt:
            base_p += f", avoid {neg_prompt}"

        image_urls, engine_used, err_summary = generate_images_with_gemini(
            base_p, count=count, aspect_ratio=aspect_ratio, image_size=image_size
        )

        if not image_urls:
            return jsonify({
                "status": "error",
                "message": err_summary or "هیچ تصویری از Gemini دریافت نشد. روی «عیب‌یابی Gemini» بزنید.",
            })

        if phone:
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE users SET image_count = image_count + ? WHERE phone = ?",
                (len(image_urls), phone),
            )
            conn.commit()
            conn.close()

        return jsonify({
            "status": "success",
            "engine": engine_used,
            "image_url": image_urls[0],
            "images": image_urls,
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/video/diag")
def video_diag():
    keys = get_kling_api_keys()
    return jsonify({
        "status": "ok",
        "kling_keys_count": len(keys),
        "base_url": KLING_BASE_URL,
        "video_path": KLING_VIDEO_PATH,
        "timeout_seconds": VIDEO_REQUEST_TIMEOUT,
        "env_present": {
            "KLING_API_KEY": bool(os.environ.get("KLING_API_KEY")),
            "KLING_API_KEYS": bool(os.environ.get("KLING_API_KEYS")),
        },
    })


@app.route("/api/video", methods=["POST"])
def generate_video():
    data = request.get_json(silent=True) or {}
    prompt = (data.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"status": "error", "message": "متن توضیح ویدیو خالی است."}), 400

    duration = int(data.get("duration") or 5)
    aspect_ratio = (data.get("aspect_ratio") or "16:9").strip()

    try:
        base_prompt = prompt
        try:
            reply = get_gemini_model_and_chat([], f"Translate into concise English video prompt: {prompt}")
            if reply:
                base_prompt = reply.split("<small")[0].strip() or prompt
        except Exception:
            base_prompt = prompt

        result, err = create_kling_video_task(base_prompt, duration=duration, aspect_ratio=aspect_ratio)
        if err or not result:
            return jsonify({"status": "error", "message": err or "خطا در ارتباط با Kling"})

        return jsonify({
            "status": "success",
            "model": KLING_VIDEO_PATH.split("/")[-1],
            "video_url": result.get("video_url"),
            "task_id": result.get("task_id"),
            "raw": result.get("raw"),
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
