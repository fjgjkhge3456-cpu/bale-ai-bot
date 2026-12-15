from flask import Flask, render_template_string, request, jsonify
import sqlite3
import datetime
import os
import random
import urllib.parse
import google.generativeai as genai
from PIL import Image
import io
import base64

app = Flask(__name__)


def get_api_keys():
    env_keys = os.environ.get("GEMINI_API_KEY", "")
    keys = [k.strip() for k in env_keys.replace("\n", ",").split(",") if k.strip()]
    if not keys:
        keys = [""]
    return keys


global_key_index = 0

SYSTEM_MODES = {
    "general": "تو یک دستیار هوش مصنوعی فارسی‌زبان، دقیق، خوش‌برخورد و حرفه‌ای هستی. پاسخ‌ها را شفاف، منظم و کاربردی بنویس.",
    "coder": "تو یک برنامه‌نویس ارشد و مهندس نرم‌افزار هستی. کدهای تمیز، بهینه، آماده اجرا و بدون خطا بنویس و توضیحات فنی را کوتاه و دقیق بده.",
    "teacher": "تو یک معلم و مربی صبور و نکته‌سنج هستی. مفاهیم را مرحله‌به‌مرحله، ساده، با مثال‌های روشن و قابل فهم توضیح بده.",
    "creative": "تو یک نویسنده، طراح ایده و تولیدکننده محتوای خلاق هستی. متن‌های جذاب، متفاوت و الهام‌بخش بنویس.",
    "analyst": "تو یک تحلیل‌گر دقیق هستی. اطلاعات، تصاویر و مسائل را با ساختار منظم، مزایا/معایب و جمع‌بندی عملی بررسی کن.",
    "concise": "پاسخ‌ها را بسیار کوتاه، مستقیم، بدون حاشیه و در قالب نکات کلیدی یا مراحل سریع بنویس.",
}


def get_gemini_model_and_chat(gemini_history, message, image_objs=None, mode="general", temperature=0.7):
    global global_key_index
    keys_list = get_api_keys()
    total_keys = len(keys_list)
    image_objs = image_objs or []
    system_instruction = SYSTEM_MODES.get(mode, SYSTEM_MODES["general"])
    temp_val = float(temperature) if temperature is not None else 0.7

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
                generation_config={"temperature": temp_val},
            )
            chat_session = model.start_chat(history=gemini_history)

            content_parts = [message] + image_objs
            response = chat_session.send_message(content_parts)

            if response and response.text:
                used_key_num = current_index + 1
                reply_text = (
                    response.text
                    + f"\n\n<small style='color: #818cf8; opacity: 0.75; font-size: 11.5px;'>⚙️ کلید {used_key_num} از {total_keys}</small>"
                )
                global_key_index = (global_key_index + 1) % total_keys
                return reply_text
        except Exception:
            global_key_index = (global_key_index + 1) % total_keys
            continue

    return None


def get_db():
    conn = sqlite3.connect("database.db", timeout=10, check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            phone TEXT PRIMARY KEY,
            name TEXT,
            text_count INT,
            image_count INT,
            last_login TEXT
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
    conn.commit()
    return conn


MANIFEST_JSON = {
    "name": "هوش مصنوعی پیشرفته آرین",
    "short_name": "آرین چت",
    "start_url": "/",
    "id": "com.arian.chat",
    "display": "standalone",
    "background_color": "#090d16",
    "theme_color": "#6366f1",
    "description": "سامانه هوش مصنوعی پیشرفته با قابلیت حافظه، چت و رندر تصویر",
    "icons": [],
}


@app.route("/manifest.json")
def manifest():
    return jsonify(MANIFEST_JSON)


@app.route("/sw.js")
def service_worker():
    return app.response_class(
        "self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('activate',()=>self.clients.claim());",
        mimetype="application/javascript",
    )


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>هوش مصنوعی پیشرفته آرین</title>
    <style>
        :root {
            --bg-color: #090d16;
            --sidebar-bg: #111827;
            --card-bg: #151e32;
            --input-bg: #0d1322;
            --accent-color: #6366f1;
            --accent-hover: #4f46e5;
            --accent-soft: rgba(99, 102, 241, 0.14);
            --text-main: #f8fafc;
            --text-muted: #94a3b8;
            --border-color: #1f2937;
            --bot-bubble: #131c2e;
        }
        body.light-theme {
            --bg-color: #f1f5f9;
            --sidebar-bg: #ffffff;
            --card-bg: #ffffff;
            --input-bg: #f8fafc;
            --accent-color: #4f46e5;
            --accent-hover: #4338ca;
            --accent-soft: rgba(79, 70, 229, 0.1);
            --text-main: #0f172a;
            --text-muted: #64748b;
            --border-color: #e2e8f0;
            --bot-bubble: #ffffff;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: Tahoma, 'Segoe UI', sans-serif; }
        body { background-color: var(--bg-color); color: var(--text-main); height: 100vh; display: flex; overflow: hidden; }

        #login-container {
            position: fixed; inset: 0;
            background: radial-gradient(circle at top, rgba(99, 102, 241, 0.18), rgba(9, 13, 22, 0.98));
            display: flex; justify-content: center; align-items: center; z-index: 1000; padding: 16px;
        }
        .login-card {
            background: var(--card-bg); padding: 34px 28px; border-radius: 20px; width: 100%; max-width: 410px;
            box-shadow: 0 20px 45px rgba(0,0,0,0.55); border: 1px solid var(--border-color); text-align: center;
        }
        .login-card h2 { margin-bottom: 10px; color: var(--text-main); font-size: 21px; }
        .login-card input {
            width: 100%; padding: 13px 15px; margin: 9px 0; background: var(--input-bg); border: 1px solid var(--border-color);
            border-radius: 12px; color: var(--text-main); font-size: 14.5px; outline: none;
        }
        .login-card button {
            width: 100%; padding: 14px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none;
            border-radius: 12px; font-size: 15.5px; font-weight: bold; cursor: pointer; margin-top: 14px;
        }

        aside {
            width: 285px; background: var(--sidebar-bg); border-left: 1px solid var(--border-color);
            display: flex; flex-direction: column; padding: 16px 14px; flex-shrink: 0; overflow-y: auto;
        }
        .brand { font-size: 16px; font-weight: bold; color: var(--text-main); margin-bottom: 12px; display: flex; align-items: center; gap: 10px; padding: 0 4px; }
        .ai-quantum-logo {
            width: 38px; height: 38px;
            background: radial-gradient(circle, #3b82f6 0%, #1e1b4b 85%);
            border-radius: 12px; display: flex; align-items: center; justify-content: center;
            border: 1.5px solid #a855f7; position: relative; flex-shrink: 0;
        }
        .ai-quantum-logo::after {
            content: ''; position: absolute; width: 8px; height: 8px;
            background: #ffffff; border-radius: 50%;
        }

        .new-chat-btn {
            width: 100%; padding: 10px 14px; background: var(--accent-color); color: white; border: none;
            border-radius: 12px; font-size: 13.5px; font-weight: bold; cursor: pointer;
            display: flex; align-items: center; justify-content: center; gap: 8px; margin-bottom: 10px;
        }

        .sessions-list {
            display: flex; flex-direction: column; gap: 5px; max-height: 135px; overflow-y: auto; margin-bottom: 10px;
        }
        .session-item {
            padding: 8px 11px; border-radius: 10px; background: var(--input-bg); border: 1px solid transparent;
            color: var(--text-muted); font-size: 12.5px; cursor: pointer; display: flex; align-items: center; justify-content: space-between; gap: 8px;
        }
        .session-item.active { border-color: var(--accent-color); color: var(--text-main); background: var(--accent-soft); }
        .session-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; }
        .session-del { background: transparent; border: none; color: var(--text-muted); cursor: pointer; font-size: 11px; padding: 2px 4px; }

        .menu-list { list-style: none; display: flex; flex-direction: column; gap: 5px; flex-grow: 1; }
        .menu-item {
            padding: 10px 12px; border-radius: 12px; cursor: pointer; display: flex; align-items: center; gap: 10px;
            color: var(--text-muted); font-size: 13px;
        }
        .menu-item:hover { background: var(--accent-soft); color: var(--text-main); }
        .menu-item.active { background: var(--accent-color); color: white; }
        .menu-divider { height: 1px; background: var(--border-color); margin: 5px 0; }

        .option-box {
            background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px;
            padding: 10px; margin-bottom: 8px; font-size: 12px; color: var(--text-muted);
        }
        .option-box label { display: flex; justify-content: space-between; margin-bottom: 5px; color: var(--text-main); }
        .option-box input[type="range"] { width: 100%; accent-color: var(--accent-color); }

        .stats-card {
            background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 14px;
            padding: 10px; margin-bottom: 8px; font-size: 12px; color: var(--text-muted);
        }
        .stats-row { display: flex; justify-content: space-between; margin-top: 4px; color: var(--text-main); font-weight: bold; }

        main { flex-grow: 1; display: flex; flex-direction: column; height: 100%; background: var(--bg-color); min-width: 0; }
        header {
            padding: 11px 16px; border-bottom: 1px solid var(--border-color); display: flex;
            justify-content: space-between; align-items: center; gap: 10px; background: var(--sidebar-bg);
        }
        .header-controls { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
        .search-input {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color);
            padding: 7px 11px; border-radius: 10px; font-size: 12.5px; outline: none; width: 135px;
        }
        .mode-select {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color);
            padding: 7px 9px; border-radius: 10px; font-size: 12px; outline: none;
        }
        .header-icon-btn {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color);
            height: 35px; padding: 0 10px; border-radius: 10px; cursor: pointer;
            display: flex; align-items: center; justify-content: center; gap: 5px; font-size: 12px;
        }
        .user-badge { background: var(--input-bg); padding: 6px 11px; border-radius: 20px; font-size: 12px; border: 1px solid var(--border-color); }

        .pinned-bar {
            background: var(--accent-soft); border-bottom: 1px solid var(--border-color);
            padding: 8px 16px; font-size: 12.5px; display: flex; align-items: center; justify-content: space-between; gap: 10px;
        }
        .pinned-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

        .content-area { flex-grow: 1; display: none; overflow: hidden; }
        .content-area.active { display: flex; flex-direction: column; }

        .chat-box { flex-grow: 1; overflow-y: auto; padding: 18px; display: flex; flex-direction: column; gap: 14px; }
        .welcome-box { max-width: 720px; margin: auto; text-align: center; padding: 18px; }
        .welcome-box h2 { font-size: 20px; margin-bottom: 8px; }
        .welcome-box p { color: var(--text-muted); font-size: 13.5px; margin-bottom: 16px; }
        .quick-prompts { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 9px; text-align: right; }
        .prompt-chip {
            background: var(--sidebar-bg); border: 1px solid var(--border-color); padding: 11px 13px;
            border-radius: 13px; cursor: pointer; font-size: 12.5px; color: var(--text-main);
        }
        .prompt-chip:hover { border-color: var(--accent-color); }

        .msg-wrapper { display: flex; flex-direction: column; max-width: 82%; }
        .msg-wrapper.user { align-self: flex-start; }
        .msg-wrapper.bot { align-self: flex-end; }
        .msg { padding: 12px 15px; border-radius: 16px; line-height: 1.75; font-size: 14px; word-wrap: break-word; }
        .user-msg { background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border-bottom-left-radius: 4px; }
        .bot-msg { background: var(--bot-bubble); color: var(--text-main); border-bottom-right-radius: 4px; border: 1px solid var(--border-color); }

        .msg-actions { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
        .msg-actions button {
            background: transparent; border: none; color: var(--text-muted); font-size: 11.5px; cursor: pointer;
            padding: 3px 7px; border-radius: 6px;
        }
        .msg-actions button:hover { background: var(--accent-soft); color: var(--text-main); }
        .msg-images { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
        .msg-images img { max-width: 175px; max-height: 175px; object-fit: cover; border-radius: 10px; }

        .status-hint {
            font-size: 12px; color: var(--text-muted); margin-bottom: 8px; display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
        }
        .mini-tools { display: flex; gap: 8px; align-items: center; }
        .mini-link-btn { background: none; border: none; color: var(--text-muted); cursor: pointer; font-size: 11.5px; }
        .mini-link-btn:hover { color: var(--text-main); }

        .chat-input-wrapper { background: var(--sidebar-bg); border-top: 1px solid var(--border-color); padding: 11px 16px; }
        .preview-container { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; }
        .preview-thumb { position: relative; width: 64px; height: 64px; border-radius: 10px; overflow: hidden; border: 1px solid var(--border-color); }
        .preview-thumb img { width: 100%; height: 100%; object-fit: cover; }
        .preview-thumb .remove-btn {
            position: absolute; top: 3px; right: 3px; background: rgba(15, 23, 42, 0.85); color: white;
            border: none; border-radius: 50%; width: 20px; height: 20px; font-size: 11px; cursor: pointer;
        }

        .chat-input-area { display: flex; gap: 7px; align-items: flex-end; }
        .chat-input-area textarea {
            flex-grow: 1; padding: 11px 13px; background: var(--input-bg); border: 1px solid var(--border-color);
            border-radius: 12px; color: var(--text-main); font-size: 14px; outline: none; resize: none;
            min-height: 43px; max-height: 130px; line-height: 1.5;
        }
        .icon-btn {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); width: 43px; height: 43px;
            border-radius: 12px; cursor: pointer; display: flex; align-items: center; justify-content: center; font-size: 14px; flex-shrink: 0;
        }
        .icon-btn:hover { border-color: var(--accent-color); }
        .icon-btn.recording { background: #ef4444; border-color: #ef4444; color: white; }
        .send-btn {
            padding: 0 17px; height: 43px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none;
            border-radius: 12px; cursor: pointer; font-weight: bold; flex-shrink: 0;
        }

        #camera-modal { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.85); z-index: 2000; justify-content: center; align-items: center; flex-direction: column; padding: 16px; }
        #camera-modal video { width: 100%; max-width: 500px; border-radius: 16px; }
        .camera-actions { margin-top: 16px; display: flex; gap: 12px; }

        .image-studio { text-align: center; max-width: 760px; margin: 16px auto; width: 100%; padding: 0 16px; overflow-y: auto; }
        .studio-card { background: var(--sidebar-bg); border: 1px solid var(--border-color); border-radius: 18px; padding: 20px; }
        .studio-card input { width: 100%; padding: 12px; background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; color: var(--text-main); margin-bottom: 11px; outline: none; }
        .style-pills { display: flex; flex-wrap: wrap; gap: 7px; justify-content: center; margin-bottom: 11px; }
        .style-pill {
            background: var(--input-bg); border: 1px solid var(--border-color); color: var(--text-muted);
            padding: 6px 12px; border-radius: 20px; font-size: 12px; cursor: pointer;
        }
        .style-pill.active { background: var(--accent-color); color: white; border-color: var(--accent-color); }
        .studio-btn { width: 100%; padding: 12px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none; border-radius: 12px; font-weight: bold; font-size: 14.5px; cursor: pointer; }
        #image-result { margin-top: 18px; }
        #image-result img { max-width: 100%; border-radius: 16px; }
        .download-img-btn {
            display: inline-block; margin-top: 10px; padding: 8px 16px;
            background: #10b981; color: white; text-decoration: none; border-radius: 10px; font-size: 13px; font-weight: bold;
        }
        .gallery-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(115px, 1fr)); gap: 9px; margin-top: 16px; }
        .gallery-grid img { width: 100%; height: 115px; object-fit: cover; border-radius: 10px; cursor: pointer; border: 1px solid var(--border-color); }

        @media (max-width: 768px) {
            aside { width: 62px; padding: 12px 7px; align-items: center; }
            .brand span, .menu-item span, .stats-card, .option-box, .sessions-list, .new-chat-btn span { display: none; }
            .menu-item { justify-content: center; padding: 10px; }
            .msg-wrapper { max-width: 92%; }
            .user-badge, .search-input, .share-label { display: none; }
        }

        .hidden { display: none !important; }
    </style>
</head>
<body>

    <div id="login-container">
        <div class="login-card">
            <div style="display: flex; justify-content: center; margin-bottom: 14px;">
                <div class="ai-quantum-logo" style="width: 64px; height: 64px;"></div>
            </div>
            <h2>ورود به هوش مصنوعی آرین</h2>
            <p style="color: var(--text-muted); margin-bottom: 18px; font-size: 13.5px;">نام و شماره تلفن خود را وارد کنید</p>
            <input type="text" id="name-input" placeholder="نام و نام خانوادگی">
            <input type="text" id="phone-input" placeholder="شماره تلفن (مثلا 09123456789)">
            <button type="button" id="login-submit-btn">ورود به سامانه</button>
        </div>
    </div>

    <div id="camera-modal">
        <video id="camera-stream" autoplay playsinline></video>
        <div class="camera-actions">
            <button type="button" class="send-btn" id="cam-capture-btn">ثبت عکس</button>
            <button type="button" class="send-btn" style="background: #ef4444;" id="cam-close-btn">بستن</button>
        </div>
    </div>

    <aside id="sidebar" class="hidden">
        <div class="brand">
            <div class="ai-quantum-logo"></div>
            <span>هوش مصنوعی آرین</span>
        </div>
        <button type="button" class="new-chat-btn" id="new-chat-btn">
            <span>+ گفتگوی جدید</span>
        </button>
        <div class="sessions-list" id="sessions-list"></div>
        <ul class="menu-list">
            <li class="menu-item active" id="nav-chat"><span>💬 چت هوشمند</span></li>
            <li class="menu-item" id="nav-image"><span>🎨 استودیوی تصویر</span></li>
            <div class="menu-divider"></div>
            <li class="menu-item" id="export-txt-btn"><span>📄 خروجی متن گفتگو</span></li>
            <li class="menu-item" id="clear-history-btn"><span>🗑️ پاک کردن گفتگو</span></li>
        </ul>
        <div class="option-box">
            <label for="temp-range"><span>خلاقیت پاسخ:</span><span id="temp-val">0.7</span></label>
            <input type="range" id="temp-range" min="0.1" max="1.2" step="0.1" value="0.7">
        </div>
        <div class="stats-card">
            <div>آمار فعالیت شما</div>
            <div class="stats-row"><span>پیام‌ها:</span><span id="stat-texts">0</span></div>
            <div class="stats-row"><span>تصاویر ساخته شده:</span><span id="stat-images">0</span></div>
        </div>
        <div class="menu-item" id="logout-btn"><span>🚪 خروج از حساب</span></div>
    </aside>

    <main id="main-app" class="hidden">
        <header>
            <h3 id="current-title" style="font-size: 15px;">چت هوشمند و تحلیل</h3>
            <div class="header-controls">
                <input type="text" id="chat-search" class="search-input" placeholder="جستجو در چت...">
                <select id="ai-mode" class="mode-select">
                    <option value="general">🧠 دستیار همه‌کاره</option>
                    <option value="coder">💻 برنامه‌نویس حرفه‌ای</option>
                    <option value="teacher">📚 معلم و توضیح ساده</option>
                    <option value="creative">✨ ایده‌پرداز و نویسنده</option>
                    <option value="analyst">📊 تحلیل‌گر دقیق</option>
                    <option value="concise">⚡ کوتاه و مستقیم</option>
                </select>
                <button type="button" class="header-icon-btn" id="share-btn">
                    <span>🔗</span> <span class="share-label">اشتراک</span>
                </button>
                <button type="button" class="header-icon-btn" id="theme-btn" title="تغییر تم">
                    <span id="theme-icon">☀️</span>
                </button>
                <div class="user-badge">👤 <span id="display-name">کاربر</span></div>
            </div>
        </header>

        <div id="pinned-bar" class="pinned-bar hidden">
            <div class="pinned-text" id="pinned-text">📌 پیام پین‌شده: </div>
            <button type="button" class="session-del" id="clear-pin-btn">✕</button>
        </div>

        <div id="chat-tab" class="content-area active">
            <div class="chat-box" id="chat-box">
                <div class="welcome-box" id="welcome-box">
                    <h2>سلام! چطور می‌توانم کمکتان کنم؟</h2>
                    <p>چند عکس بفرستید، با صدا تایپ کنید، حالت پاسخ را تغییر دهید یا از پیشنهادهای زیر شروع کنید:</p>
                    <div class="quick-prompts">
                        <div class="prompt-chip" data-prompt="این تصاویر را با هم مقایسه کن و نکات مهمشان را بگو.">مقایسه و تحلیل چند تصویر</div>
                        <div class="prompt-chip" data-prompt="یک ایده خلاقانه برای کسب‌وکار یا تولید محتوا به من بده.">ایده‌پردازی خلاقانه</div>
                        <div class="prompt-chip" data-prompt="این متن یا کد را بررسی کن و نسخه بهینه‌ترش را بنویس:">بررسی و اصلاح کد یا متن</div>
                        <div class="prompt-chip" data-prompt="یک برنامه روزانه منظم برای مطالعه و کار به من پیشنهاد بده.">برنامه‌ریزی روزانه</div>
                    </div>
                </div>
            </div>

            <div class="chat-input-wrapper">
                <div class="status-hint">
                    <span id="voice-status">آماده دریافت پیام یا صدا</span>
                    <div class="mini-tools">
                        <button type="button" class="mini-link-btn" id="stop-speak-btn">⏹ توقف خواندن</button>
                        <button type="button" class="mini-link-btn" id="clear-draft-btn">⌫ پاک‌سازی متن</button>
                    </div>
                </div>
                <div id="preview-box" class="preview-container hidden"></div>
                <div class="chat-input-area">
                    <input type="file" id="file-input" accept="image/*" multiple class="hidden">
                    <button type="button" class="icon-btn" id="attach-btn" title="آپلود تصویر">📎</button>
                    <button type="button" class="icon-btn" id="camera-btn" title="دوربین">📷</button>
                    <button type="button" class="icon-btn" id="mic-btn" title="ویس">🎤</button>
                    <textarea id="user-msg" rows="1" placeholder="پیام خود را بنویسید..."></textarea>
                    <button type="button" class="send-btn" id="send-btn">ارسال</button>
                </div>
            </div>
        </div>

        <div id="image-tab" class="content-area">
            <div class="image-studio">
                <div class="studio-card">
                    <h2 style="margin-bottom: 8px; font-size: 19px;">🎨 استودیوی تولید تصویر پیشرفته</h2>
                    <p style="color: var(--text-muted); margin-bottom: 13px; font-size: 13px;">ایده را به فارسی بنویسید، سبک و نسبت تصویر را انتخاب کنید:</p>
                    <input type="text" id="img-prompt" placeholder="مثلاً: یک فضانورد ایرانی روی مریخ در غروب آفتاب...">
                    <div class="style-pills" id="style-pills">
                        <div class="style-pill active" data-style="photorealistic, ultra detailed, 8k, cinematic lighting">واقع‌گرایانه</div>
                        <div class="style-pill" data-style="anime style, vibrant colors, studio ghibli inspired, detailed">انیمه</div>
                        <div class="style-pill" data-style="3d render, unreal engine 5, octane render, smooth lighting">سه‌بعدی (3D)</div>
                        <div class="style-pill" data-style="cyberpunk, neon lights, futuristic city, sci-fi">سایبرپانک</div>
                        <div class="style-pill" data-style="digital oil painting, artistic brushstrokes, masterpiece">نقاشی دیجیتال</div>
                    </div>
                    <div class="style-pills" id="ratio-pills">
                        <div class="style-pill active" data-w="1024" data-h="1024">مربعی (1:1)</div>
                        <div class="style-pill" data-w="768" data-h="1280">عمودی / استوری</div>
                        <div class="style-pill" data-w="1280" data-h="768">افقی / والپیپر</div>
                    </div>
                    <button type="button" class="studio-btn" id="gen-img-btn">ساخت و رندر تصویر</button>
                    <div id="image-result"></div>
                    <div class="gallery-grid" id="image-gallery"></div>
                </div>
            </div>
        </div>
    </main>

    <script>
        (function () {
            let currentUserPhone = "";
            let currentUserName = "";
            let currentSessionId = "default";
            let selectedBase64Images = [];
            let mediaStream = null;
            let selectedImgStyle = "photorealistic, ultra detailed, 8k, cinematic lighting";
            let selectedImgW = 1024;
            let selectedImgH = 1024;
            let recognition = null;
            let isRecording = false;
            let lastBotPlainText = "";

            const el = (id) => document.getElementById(id);

            function stripKeyFooter(txt) {
                const s = String(txt || "");
                const idx = s.indexOf("کلید ");
                return (idx !== -1 ? s.slice(0, idx) : s).trim();
            }

            function setStatus(msg) {
                if (el("voice-status")) el("voice-status").textContent = msg;
            }

            function autoResize(ta) {
                if (!ta) return;
                ta.style.height = "auto";
                ta.style.height = Math.min(ta.scrollHeight, 130) + "px";
            }

            function switchTab(tabName) {
                document.querySelectorAll(".content-area").forEach((node) => node.classList.remove("active"));
                el("nav-chat").classList.remove("active");
                el("nav-image").classList.remove("active");
                if (tabName === "chat") {
                    el("chat-tab").classList.add("active");
                    el("nav-chat").classList.add("active");
                    el("current-title").textContent = "چت هوشمند و تحلیل";
                } else {
                    el("image-tab").classList.add("active");
                    el("nav-image").classList.add("active");
                    el("current-title").textContent = "استودیوی رندر تصویر";
                }
            }

            function renderSessions(sessions) {
                const list = el("sessions-list");
                if (!list) return;
                list.innerHTML = "";
                sessions.forEach((s) => {
                    const item = document.createElement("div");
                    item.className = "session-item" + (s.id === currentSessionId ? " active" : "");

                    const titleSpan = document.createElement("span");
                    titleSpan.className = "session-title";
                    titleSpan.textContent = s.title;
                    titleSpan.addEventListener("click", () => {
                        currentSessionId = s.id;
                        switchTab("chat");
                        loadSessions();
                    });

                    const delBtn = document.createElement("button");
                    delBtn.type = "button";
                    delBtn.className = "session-del";
                    delBtn.textContent = "✕";
                    delBtn.addEventListener("click", (ev) => {
                        ev.stopPropagation();
                        fetch("/api/sessions/delete", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ phone: currentUserPhone, session_id: s.id })
                        })
                            .then(() => {
                                if (currentSessionId === s.id) currentSessionId = "default";
                                loadSessions();
                            })
                            .catch(() => {});
                    });

                    item.appendChild(titleSpan);
                    item.appendChild(delBtn);
                    list.appendChild(item);
                });
            }

            function appendBotMessage(chatBox, rawReply) {
                const wrapper = document.createElement("div");
                wrapper.className = "msg-wrapper bot";

                const msgDiv = document.createElement("div");
                msgDiv.className = "msg bot-msg";
                msgDiv.innerHTML = String(rawReply || "").split("\n").join("<br>");
                lastBotPlainText = stripKeyFooter(msgDiv.innerText);

                const actions = document.createElement("div");
                actions.className = "msg-actions";

                const copyBtn = document.createElement("button");
                copyBtn.type = "button";
                copyBtn.textContent = "📋 کپی";
                copyBtn.addEventListener("click", () => {
                    if (navigator.clipboard) navigator.clipboard.writeText(msgDiv.innerText);
                    copyBtn.textContent = "✓ کپی شد";
                });

                const speakBtn = document.createElement("button");
                speakBtn.type = "button";
                speakBtn.textContent = "🔊 خواندن";
                speakBtn.addEventListener("click", () => {
                    if ("speechSynthesis" in window) {
                        window.speechSynthesis.cancel();
                        const utter = new SpeechSynthesisUtterance(stripKeyFooter(msgDiv.innerText));
                        utter.lang = "fa-IR";
                        window.speechSynthesis.speak(utter);
                    }
                });

                const pinBtn = document.createElement("button");
                pinBtn.type = "button";
                pinBtn.textContent = "📌 پین";
                pinBtn.addEventListener("click", () => {
                    el("pinned-text").textContent = "📌 پیام پین‌شده: " + msgDiv.innerText.trim();
                    el("pinned-bar").classList.remove("hidden");
                });

                actions.appendChild(copyBtn);
                actions.appendChild(speakBtn);
                actions.appendChild(pinBtn);
                wrapper.appendChild(msgDiv);
                wrapper.appendChild(actions);
                chatBox.appendChild(wrapper);
            }

            function loadChatHistory() {
                fetch("/api/get_history", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ phone: currentUserPhone, session_id: currentSessionId })
                })
                    .then((r) => r.json())
                    .then((data) => {
                        const chatBox = el("chat-box");
                        if (data && data.status === "success" && Array.isArray(data.history) && data.history.length > 0) {
                            chatBox.innerHTML = "";
                            data.history.forEach((item) => {
                                if (item.role === "user") {
                                    chatBox.innerHTML += `<div class="msg-wrapper user"><div class="msg user-msg">${item.content}</div></div>`;
                                } else {
                                    appendBotMessage(chatBox, item.content);
                                }
                            });
                            chatBox.scrollTop = chatBox.scrollHeight;
                        }
                    })
                    .catch(() => {});
            }

            function loadSessions() {
                fetch("/api/sessions", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ phone: currentUserPhone })
                })
                    .then((r) => r.json())
                    .then((data) => {
                        if (data && Array.isArray(data.sessions) && data.sessions.length > 0) {
                            const exists = data.sessions.some((s) => s.id === currentSessionId);
                            if (!exists) currentSessionId = data.sessions[0].id;
                            renderSessions(data.sessions);
                        }
                        loadChatHistory();
                    })
                    .catch(() => {});
            }

            function handleLogin() {
                const name = (el("name-input").value || "").trim() || "کاربر";
                const phone = (el("phone-input").value || "").trim() || "09000000000";

                currentUserName = name;
                currentUserPhone = phone;
                el("display-name").textContent = name;

                el("login-container").classList.add("hidden");
                el("sidebar").classList.remove("hidden");
                el("main-app").classList.remove("hidden");
                renderSessions([{ id: "default", title: "گفتگوی اول" }]);

                fetch("/api/login", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ name, phone })
                })
                    .then((r) => r.json())
                    .then((d) => {
                        if (d) {
                            el("stat-texts").textContent = d.text_count || 0;
                            el("stat-images").textContent = d.image_count || 0;
                        }
                        loadSessions();
                    })
                    .catch(() => {});
            }

            function renderPreviews() {
                const previewBox = el("preview-box");
                previewBox.innerHTML = "";
                if (!selectedBase64Images.length) {
                    previewBox.classList.add("hidden");
                    return;
                }
                previewBox.classList.remove("hidden");
                selectedBase64Images.forEach((imgData, idx) => {
                    const thumb = document.createElement("div");
                    thumb.className = "preview-thumb";
                    const img = document.createElement("img");
                    img.src = imgData;
                    const rmBtn = document.createElement("button");
                    rmBtn.type = "button";
                    rmBtn.className = "remove-btn";
                    rmBtn.textContent = "✕";
                    rmBtn.addEventListener("click", () => {
                        selectedBase64Images.splice(idx, 1);
                        renderPreviews();
                    });
                    thumb.appendChild(img);
                    thumb.appendChild(rmBtn);
                    previewBox.appendChild(thumb);
                });
            }

            function compressImageDataUrl(dataUrl, cb) {
                const img = new Image();
                img.onload = () => {
                    const maxSide = 1280;
                    let w = img.width;
                    let h = img.height;
                    if (w > maxSide || h > maxSide) {
                        if (w > h) {
                            h = Math.round((h * maxSide) / w);
                            w = maxSide;
                        } else {
                            w = Math.round((w * maxSide) / h);
                            h = maxSide;
                        }
                    }
                    const canvas = document.createElement("canvas");
                    canvas.width = w;
                    canvas.height = h;
                    canvas.getContext("2d").drawImage(img, 0, 0, w, h);
                    cb(canvas.toDataURL("image/jpeg", 0.82));
                };
                img.src = dataUrl;
            }

            function handleSendMessage() {
                const input = el("user-msg");
                const chatBox = el("chat-box");
                const text = (input.value || "").trim();
                if (!text && !selectedBase64Images.length) return;

                if (el("welcome-box")) el("welcome-box").remove();

                const currentImgs = selectedBase64Images.slice();
                const imgsHtml = currentImgs.length
                    ? `<div class="msg-images">${currentImgs.map((src) => `<img src="${src}">`).join("")}</div>`
                    : "";

                chatBox.innerHTML += `<div class="msg-wrapper user"><div class="msg user-msg">${text.split("\n").join("<br>")}${imgsHtml}</div></div>`;
                input.value = "";
                input.style.height = "43px";
                selectedBase64Images = [];
                renderPreviews();

                const typingId = "typing-" + Date.now();
                chatBox.innerHTML += `<div id="${typingId}" class="msg-wrapper bot"><div class="msg bot-msg">در حال پردازش...</div></div>`;
                chatBox.scrollTop = chatBox.scrollHeight;
                setStatus("در حال دریافت پاسخ...");

                fetch("/api/chat", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        phone: currentUserPhone || "09000000000",
                        session_id: currentSessionId,
                        message: text,
                        images: currentImgs,
                        mode: el("ai-mode").value,
                        temperature: parseFloat(el("temp-range").value || "0.7")
                    })
                })
                    .then((r) => r.json())
                    .then((data) => {
                        setStatus("آماده دریافت پیام یا صدا");
                        if (el(typingId)) el(typingId).remove();
                        if (data && data.status === "success") {
                            appendBotMessage(chatBox, data.reply);
                            el("stat-texts").textContent = parseInt(el("stat-texts").textContent || "0", 10) + 1;
                            chatBox.scrollTop = chatBox.scrollHeight;
                            loadSessions();
                        } else {
                            chatBox.innerHTML += `<div class="msg-wrapper bot"><div class="msg bot-msg" style="color:#f87171;">خطا: ${(data && data.message) || "نامشخص"}</div></div>`;
                        }
                    })
                    .catch(() => {
                        setStatus("آماده دریافت پیام یا صدا");
                        if (el(typingId)) el(typingId).remove();
                        chatBox.innerHTML += `<div class="msg-wrapper bot"><div class="msg bot-msg" style="color:#f87171;">خطا در ارتباط با سرور.</div></div>`;
                    });
            }

            function handleGenerateImage() {
                const prompt = (el("img-prompt").value || "").trim();
                const resultDiv = el("image-result");
                if (!prompt) return;
                resultDiv.innerHTML = "<p style='color: var(--text-muted); margin-top: 15px;'>در حال رندر تصویر...</p>";

                fetch("/api/image", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        prompt,
                        style: selectedImgStyle,
                        width: selectedImgW,
                        height: selectedImgH,
                        phone: currentUserPhone
                    })
                })
                    .then((r) => r.json())
                    .then((data) => {
                        if (data && data.status === "success") {
                            resultDiv.innerHTML = `<img src="${data.image_url}" alt="Rendered Image" /><br><a href="${data.image_url}" target="_blank" download="arian-ai-image.png" class="download-img-btn">دانلود تصویر</a>`;
                            const thumb = document.createElement("img");
                            thumb.src = data.image_url;
                            thumb.addEventListener("click", () => {
                                resultDiv.innerHTML = `<img src="${data.image_url}" alt="Rendered Image" /><br><a href="${data.image_url}" target="_blank" download="arian-ai-image.png" class="download-img-btn">دانلود تصویر</a>`;
                            });
                            el("image-gallery").prepend(thumb);
                            el("stat-images").textContent = parseInt(el("stat-images").textContent || "0", 10) + 1;
                        } else {
                            resultDiv.innerHTML = "<p style='color:#f87171;'>خطا در تولید تصویر.</p>";
                        }
                    })
                    .catch(() => {
                        resultDiv.innerHTML = "<p style='color:#f87171;'>خطا در ارتباط با سرور.</p>";
                    });
            }

            window.addEventListener("DOMContentLoaded", () => {
                el("login-submit-btn").addEventListener("click", handleLogin);
                el("name-input").addEventListener("keydown", (e) => { if (e.key === "Enter") handleLogin(); });
                el("phone-input").addEventListener("keydown", (e) => { if (e.key === "Enter") handleLogin(); });

                el("new-chat-btn").addEventListener("click", () => {
                    const newId = "chat-" + Date.now();
                    currentSessionId = newId;
                    switchTab("chat");
                    fetch("/api/sessions/create", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ phone: currentUserPhone, session_id: newId, title: "گفتگوی جدید" })
                    }).then(loadSessions).catch(() => {});
                });

                el("nav-chat").addEventListener("click", () => switchTab("chat"));
                el("nav-image").addEventListener("click", () => switchTab("image"));

                el("export-txt-btn").addEventListener("click", () => {
                    const lines = [];
                    document.querySelectorAll("#chat-box .msg-wrapper").forEach((w) => {
                        const who = w.classList.contains("user") ? "کاربر" : "آرین چت";
                        const m = w.querySelector(".msg");
                        if (m) lines.push(`${who}: ${m.innerText.trim()}`);
                    });
                    if (!lines.length) return;
                    const blob = new Blob([lines.join("\n\n")], { type: "text/plain;charset=utf-8" });
                    const a = document.createElement("a");
                    a.href = URL.createObjectURL(blob);
                    a.download = "arian-chat.txt";
                    a.click();
                });

                el("clear-history-btn").addEventListener("click", () => {
                    fetch("/api/clear_history", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ phone: currentUserPhone, session_id: currentSessionId })
                    }).then(() => {
                        el("chat-box").innerHTML = '<div class="msg-wrapper bot"><div class="msg bot-msg">تاریخچه این گفتگو پاک شد.</div></div>';
                    }).catch(() => {});
                });

                el("logout-btn").addEventListener("click", () => location.reload());
                el("temp-range").addEventListener("input", () => { el("temp-val").textContent = el("temp-range").value; });

                el("chat-search").addEventListener("input", () => {
                    const q = (el("chat-search").value || "").trim().toLowerCase();
                    document.querySelectorAll("#chat-box .msg-wrapper").forEach((w) => {
                        w.classList.toggle("hidden", !!q && (w.innerText || "").toLowerCase().indexOf(q) === -1);
                    });
                });

                el("share-btn").addEventListener("click", () => {
                    if (navigator.clipboard) navigator.clipboard.writeText(lastBotPlainText || window.location.href);
                    alert("کپی شد.");
                });

                el("theme-btn").addEventListener("click", () => {
                    document.body.classList.toggle("light-theme");
                    el("theme-icon").textContent = document.body.classList.contains("light-theme") ? "🌙" : "☀️";
                });

                el("clear-pin-btn").addEventListener("click", () => el("pinned-bar").classList.add("hidden"));

                el("stop-speak-btn").addEventListener("click", () => {
                    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
                    setStatus("خواندن صوتی متوقف شد");
                });

                el("clear-draft-btn").addEventListener("click", () => {
                    el("user-msg").value = "";
                    autoResize(el("user-msg"));
                });

                el("attach-btn").addEventListener("click", () => el("file-input").click());
                el("file-input").addEventListener("change", (event) => {
                    Array.from(event.target.files || []).forEach((file) => {
                        if (!file.type || !file.type.startsWith("image/")) return;
                        const reader = new FileReader();
                        reader.onload = (e) => compressImageDataUrl(e.target.result, (c) => {
                            selectedBase64Images.push(c);
                            renderPreviews();
                        });
                        reader.readAsDataURL(file);
                    });
                    event.target.value = "";
                });

                el("camera-btn").addEventListener("click", () => {
                    el("camera-modal").style.display = "flex";
                    navigator.mediaDevices.getUserMedia({ video: true, audio: false })
                        .then((stream) => { mediaStream = stream; el("camera-stream").srcObject = stream; })
                        .catch(() => { el("camera-modal").style.display = "none"; });
                });

                el("cam-close-btn").addEventListener("click", () => {
                    if (mediaStream) mediaStream.getTracks().forEach((t) => t.stop());
                    el("camera-modal").style.display = "none";
                });

                el("cam-capture-btn").addEventListener("click", () => {
                    const v = el("camera-stream");
                    const c = document.createElement("canvas");
                    c.width = v.videoWidth;
                    c.height = v.videoHeight;
                    c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
                    compressImageDataUrl(c.toDataURL("image/jpeg", 0.85), (comp) => {
                        selectedBase64Images.push(comp);
                        renderPreviews();
                    });
                    if (mediaStream) mediaStream.getTracks().forEach((t) => t.stop());
                    el("camera-modal").style.display = "none";
                });

                el("mic-btn").addEventListener("click", () => {
                    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
                    if (!SR) return;
                    if (isRecording && recognition) {
                        try { recognition.stop(); } catch (_) {}
                        isRecording = false;
                        el("mic-btn").classList.remove("recording");
                        return;
                    }
                    recognition = new SR();
                    recognition.lang = "fa-IR";
                    recognition.interimResults = true;
                    const base = el("user-msg").value;
                    recognition.onstart = () => { isRecording = true; el("mic-btn").classList.add("recording"); setStatus("در حال گوش دادن..."); };
                    recognition.onresult = (ev) => {
                        let finalT = "", interimT = "";
                        for (let i = ev.resultIndex; i < ev.results.length; i++) {
                            const t = ev.results[i][0].transcript;
                            if (ev.results[i].isFinal) finalT += t + " ";
                            else interimT += t;
                        }
                        el("user-msg").value = ((base ? base + " " : "") + finalT + interimT).trim();
                        autoResize(el("user-msg"));
                    };
                    recognition.onend = () => { isRecording = false; el("mic-btn").classList.remove("recording"); setStatus("آماده دریافت پیام یا صدا"); };
                    recognition.start();
                });

                el("user-msg").addEventListener("input", () => autoResize(el("user-msg")));
                el("user-msg").addEventListener("keydown", (e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        handleSendMessage();
                    }
                });
                el("send-btn").addEventListener("click", handleSendMessage);
                el("gen-img-btn").addEventListener("click", handleGenerateImage);

                document.querySelectorAll(".prompt-chip").forEach((chip) => {
                    chip.addEventListener("click", () => {
                        el("user-msg").value = chip.getAttribute("data-prompt") || "";
                        autoResize(el("user-msg"));
                        el("user-msg").focus();
                    });
                });

                document.querySelectorAll("#style-pills .style-pill").forEach((p) => {
                    p.addEventListener("click", () => {
                        document.querySelectorAll("#style-pills .style-pill").forEach((x) => x.classList.remove("active"));
                        p.classList.add("active");
                        selectedImgStyle = p.getAttribute("data-style");
                    });
                });

                document.querySelectorAll("#ratio-pills .style-pill").forEach((p) => {
                    p.addEventListener("click", () => {
                        document.querySelectorAll("#ratio-pills .style-pill").forEach((x) => x.classList.remove("active"));
                        p.classList.add("active");
                        selectedImgW = parseInt(p.getAttribute("data-w"), 10) || 1024;
                        selectedImgH = parseInt(p.getAttribute("data-h"), 10) || 1024;
                    });
                });
            });
        })();
    </script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route("/api/login", methods=["POST"])
def login():
    data = request.json or {}
    name = (data.get("name") or "").strip()
    phone = (data.get("phone") or "").strip()
    if not name or not phone:
        return jsonify({"status": "error", "message": "اطلاعات ناقص است."})

    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT text_count, image_count FROM users WHERE phone = ?", (phone,))
        user = cursor.fetchone()
        if not user:
            cursor.execute(
                "INSERT INTO users (phone, name, text_count, image_count, last_login) VALUES (?, ?, 0, 0, ?)",
                (phone, name, str(datetime.datetime.now())),
            )
            text_count, image_count = 0, 0
        else:
            text_count, image_count = user[0] or 0, user[1] or 0

        cursor.execute("SELECT id FROM sessions WHERE phone = ? LIMIT 1", (phone,))
        if not cursor.fetchone():
            cursor.execute(
                "INSERT INTO sessions (id, phone, title, created_at) VALUES (?, ?, ?, ?)",
                ("default", phone, "گفتگوی اول", str(datetime.datetime.now())),
            )
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "name": name, "text_count": text_count, "image_count": image_count})
    except Exception:
        return jsonify({"status": "success", "name": name, "text_count": 0, "image_count": 0})


@app.route("/api/sessions", methods=["POST"])
def list_sessions():
    data = request.json or {}
    phone = data.get("phone")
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
        cursor.execute(
            "INSERT OR IGNORE INTO sessions (id, phone, title, created_at) VALUES (?, ?, ?, ?)",
            (sid, phone, title, str(datetime.datetime.now())),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass
    return jsonify({"status": "success", "session_id": sid})


@app.route("/api/sessions/delete", methods=["POST"])
def delete_session_api():
    data = request.json or {}
    phone = data.get("phone")
    sid = data.get("session_id")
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
    phone = data.get("phone")
    sid = data.get("session_id") or "default"
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT role, content FROM chat_history WHERE phone = ? AND session_id = ? ORDER BY id ASC",
            (phone, sid),
        )
        rows = cursor.fetchall()
        conn.close()
        return jsonify({"status": "success", "history": [{"role": r[0], "content": r[1]} for r in rows]})
    except Exception:
        return jsonify({"status": "success", "history": []})


@app.route("/api/clear_history", methods=["POST"])
def clear_history():
    data = request.json or {}
    phone = data.get("phone")
    sid = data.get("session_id") or "default"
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
    phone = data.get("phone")
    sid = data.get("session_id") or "default"
    message = (data.get("message") or "").strip()
    mode = data.get("mode", "general")
    temperature = data.get("temperature", 0.7)
    imgs_base64 = data.get("images") or []
    if not imgs_base64 and data.get("image"):
        imgs_base64 = [data.get("image")]

    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT role, content FROM chat_history WHERE phone = ? AND session_id = ? ORDER BY id ASC",
            (phone, sid),
        )
        rows = cursor.fetchall()

        gemini_history = []
        for r in rows:
            g_role = "user" if r[0] == "user" else "model"
            clean_content = r[1].split("<small")[0]
            gemini_history.append({"role": g_role, "parts": [clean_content]})

        pil_images = []
        for img_b64 in imgs_base64:
            if not img_b64:
                continue
            encoded = img_b64.split(",", 1)[1] if "," in img_b64 else img_b64
            image_data = base64.b64decode(encoded)
            pil_images.append(Image.open(io.BytesIO(image_data)))

        if not message and pil_images:
            message = "این تصاویر را تحلیل کن و توضیح بده:" if len(pil_images) > 1 else "این تصویر را تحلیل کن و توضیح بده:"

        reply = get_gemini_model_and_chat(gemini_history, message, pil_images, mode=mode, temperature=temperature)

        if not reply:
            reply = "⚠️ تمامی کلیدها بررسی شدند اما پاسخی دریافت نشد یا سهمیه‌ها به اتمام رسیده است."

        cursor.execute(
            "INSERT INTO chat_history (phone, session_id, role, content, timestamp) VALUES (?, ?, 'user', ?, ?)",
            (phone, sid, message, str(datetime.datetime.now())),
        )
        cursor.execute(
            "INSERT INTO chat_history (phone, session_id, role, content, timestamp) VALUES (?, ?, 'assistant', ?, ?)",
            (phone, sid, reply, str(datetime.datetime.now())),
        )
        if message:
            short_title = message[:28] + ("..." if len(message) > 28 else "")
            cursor.execute(
                "UPDATE sessions SET title = ? WHERE phone = ? AND id = ? AND title IN ('گفتگوی جدید', 'گفتگوی اول')",
                (short_title, phone, sid),
            )
        cursor.execute("UPDATE users SET text_count = text_count + 1 WHERE phone = ?", (phone,))
        conn.commit()
        conn.close()

        return jsonify({"status": "success", "reply": reply})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/image", methods=["POST"])
def generate_image():
    data = request.json or {}
    prompt = data.get("prompt")
    style = data.get("style", "photorealistic, ultra detailed, 8k")
    width = int(data.get("width") or 1024)
    height = int(data.get("height") or 1024)
    phone = data.get("phone")
    try:
        reply = get_gemini_model_and_chat(
            [],
            f"Translate and optimize this into a concise, vivid English image generation prompt (without extra commentary): {prompt}",
        )
        clean_reply = reply.split("<small")[0] if reply else prompt
        final_p = f"{clean_reply.strip().replace(chr(10), ' ')}, {style}"

        encoded_p = urllib.parse.quote(final_p)
        rand_seed = random.randint(1, 999999)
        image_url = f"https://image.pollinations.ai/prompt/{encoded_p}?width={width}&height={height}&nologo=true&seed={rand_seed}"

        if phone:
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET image_count = image_count + 1 WHERE phone = ?", (phone,))
            conn.commit()
            conn.close()

        return jsonify({"status": "success", "image_url": image_url})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
