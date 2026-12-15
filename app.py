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
}


def get_gemini_model_and_chat(gemini_history, message, image_objs=None, mode="general"):
    global global_key_index
    keys_list = get_api_keys()
    total_keys = len(keys_list)
    image_objs = image_objs or []
    system_instruction = SYSTEM_MODES.get(mode, SYSTEM_MODES["general"])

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
            width: 280px; background: var(--sidebar-bg); border-left: 1px solid var(--border-color);
            display: flex; flex-direction: column; padding: 18px 14px; flex-shrink: 0;
        }
        .brand { font-size: 16px; font-weight: bold; color: var(--text-main); margin-bottom: 14px; display: flex; align-items: center; gap: 10px; padding: 0 4px; }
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
            width: 100%; padding: 11px 14px; background: var(--accent-color); color: white; border: none;
            border-radius: 12px; font-size: 13.5px; font-weight: bold; cursor: pointer;
            display: flex; align-items: center; justify-content: center; gap: 8px; margin-bottom: 12px;
        }

        .sessions-list {
            display: flex; flex-direction: column; gap: 5px; max-height: 155px; overflow-y: auto; margin-bottom: 10px;
        }
        .session-item {
            padding: 9px 11px; border-radius: 10px; background: var(--input-bg); border: 1px solid transparent;
            color: var(--text-muted); font-size: 12.5px; cursor: pointer; display: flex; align-items: center; justify-content: space-between; gap: 8px;
        }
        .session-item.active { border-color: var(--accent-color); color: var(--text-main); background: var(--accent-soft); }
        .session-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; }
        .session-del { background: transparent; border: none; color: var(--text-muted); cursor: pointer; font-size: 11px; padding: 2px 4px; }

        .menu-list { list-style: none; display: flex; flex-direction: column; gap: 6px; flex-grow: 1; }
        .menu-item {
            padding: 11px 13px; border-radius: 12px; cursor: pointer; display: flex; align-items: center; gap: 10px;
            color: var(--text-muted); font-size: 13.5px;
        }
        .menu-item:hover { background: var(--accent-soft); color: var(--text-main); }
        .menu-item.active { background: var(--accent-color); color: white; }
        .menu-divider { height: 1px; background: var(--border-color); margin: 6px 0; }

        .stats-card {
            background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 14px;
            padding: 11px; margin-bottom: 8px; font-size: 12px; color: var(--text-muted);
        }
        .stats-row { display: flex; justify-content: space-between; margin-top: 5px; color: var(--text-main); font-weight: bold; }

        main { flex-grow: 1; display: flex; flex-direction: column; height: 100%; background: var(--bg-color); min-width: 0; }
        header {
            padding: 12px 18px; border-bottom: 1px solid var(--border-color); display: flex;
            justify-content: space-between; align-items: center; gap: 10px; background: var(--sidebar-bg);
        }
        .header-controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .search-input {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color);
            padding: 7px 12px; border-radius: 10px; font-size: 12.5px; outline: none; width: 140px;
        }
        .mode-select {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color);
            padding: 7px 10px; border-radius: 10px; font-size: 12.5px; outline: none;
        }
        .header-icon-btn {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color);
            height: 36px; padding: 0 11px; border-radius: 10px; cursor: pointer;
            display: flex; align-items: center; justify-content: center; gap: 6px; font-size: 12.5px;
        }
        .user-badge { background: var(--input-bg); padding: 6px 12px; border-radius: 20px; font-size: 12.5px; border: 1px solid var(--border-color); }

        .pinned-bar {
            background: var(--accent-soft); border-bottom: 1px solid var(--border-color);
            padding: 8px 18px; font-size: 12.5px; display: flex; align-items: center; justify-content: space-between; gap: 10px;
        }
        .pinned-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

        .content-area { flex-grow: 1; display: none; overflow: hidden; }
        .content-area.active { display: flex; flex-direction: column; }

        .chat-box { flex-grow: 1; overflow-y: auto; padding: 20px; display: flex; flex-direction: column; gap: 15px; }
        .welcome-box { max-width: 680px; margin: auto; text-align: center; padding: 20px; }
        .welcome-box h2 { font-size: 20px; margin-bottom: 8px; }
        .welcome-box p { color: var(--text-muted); font-size: 13.5px; margin-bottom: 18px; }
        .quick-prompts { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; text-align: right; }
        .prompt-chip {
            background: var(--sidebar-bg); border: 1px solid var(--border-color); padding: 12px 14px;
            border-radius: 14px; cursor: pointer; font-size: 13px; color: var(--text-main);
        }

        .msg-wrapper { display: flex; flex-direction: column; max-width: 80%; }
        .msg-wrapper.user { align-self: flex-start; }
        .msg-wrapper.bot { align-self: flex-end; }
        .msg { padding: 13px 16px; border-radius: 16px; line-height: 1.75; font-size: 14.5px; word-wrap: break-word; }
        .user-msg { background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border-bottom-left-radius: 4px; }
        .bot-msg { background: var(--bot-bubble); color: var(--text-main); border-bottom-right-radius: 4px; border: 1px solid var(--border-color); }

        .msg-actions { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
        .msg-actions button {
            background: transparent; border: none; color: var(--text-muted); font-size: 12px; cursor: pointer;
            padding: 3px 7px; border-radius: 6px;
        }
        .msg-images { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
        .msg-images img { max-width: 175px; max-height: 175px; object-fit: cover; border-radius: 10px; }

        .status-hint {
            font-size: 12px; color: var(--text-muted); margin-bottom: 8px; display: flex; align-items: center; justify-content: space-between;
        }

        .chat-input-wrapper { background: var(--sidebar-bg); border-top: 1px solid var(--border-color); padding: 12px 18px; }
        .preview-container { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; }
        .preview-thumb { position: relative; width: 64px; height: 64px; border-radius: 10px; overflow: hidden; border: 1px solid var(--border-color); }
        .preview-thumb img { width: 100%; height: 100%; object-fit: cover; }
        .preview-thumb .remove-btn {
            position: absolute; top: 3px; right: 3px; background: rgba(15, 23, 42, 0.85); color: white;
            border: none; border-radius: 50%; width: 20px; height: 20px; font-size: 11px; cursor: pointer;
        }

        .chat-input-area { display: flex; gap: 8px; align-items: flex-end; }
        .chat-input-area textarea {
            flex-grow: 1; padding: 11px 14px; background: var(--input-bg); border: 1px solid var(--border-color);
            border-radius: 12px; color: var(--text-main); font-size: 14.5px; outline: none; resize: none;
            min-height: 44px; max-height: 130px; line-height: 1.5;
        }
        .icon-btn {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); width: 44px; height: 44px;
            border-radius: 12px; cursor: pointer; display: flex; align-items: center; justify-content: center; font-size: 14px; flex-shrink: 0;
        }
        .icon-btn.recording { background: #ef4444; border-color: #ef4444; color: white; }
        .send-btn {
            padding: 0 18px; height: 44px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none;
            border-radius: 12px; cursor: pointer; font-weight: bold; flex-shrink: 0;
        }

        #camera-modal { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.85); z-index: 2000; justify-content: center; align-items: center; flex-direction: column; padding: 16px; }
        #camera-modal video { width: 100%; max-width: 500px; border-radius: 16px; }
        .camera-actions { margin-top: 16px; display: flex; gap: 12px; }

        .image-studio { text-align: center; max-width: 740px; margin: 20px auto; width: 100%; padding: 0 18px; overflow-y: auto; }
        .studio-card { background: var(--sidebar-bg); border: 1px solid var(--border-color); border-radius: 18px; padding: 22px; }
        .studio-card input { width: 100%; padding: 13px; background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; color: var(--text-main); margin-bottom: 12px; outline: none; }
        .style-pills { display: flex; flex-wrap: wrap; gap: 7px; justify-content: center; margin-bottom: 12px; }
        .style-pill {
            background: var(--input-bg); border: 1px solid var(--border-color); color: var(--text-muted);
            padding: 6px 12px; border-radius: 20px; font-size: 12.5px; cursor: pointer;
        }
        .style-pill.active { background: var(--accent-color); color: white; border-color: var(--accent-color); }
        .studio-btn { width: 100%; padding: 13px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none; border-radius: 12px; font-weight: bold; font-size: 15px; cursor: pointer; }
        #image-result { margin-top: 20px; }
        #image-result img { max-width: 100%; border-radius: 16px; }
        .download-img-btn {
            display: inline-block; margin-top: 12px; padding: 9px 18px;
            background: #10b981; color: white; text-decoration: none; border-radius: 10px; font-size: 13.5px; font-weight: bold;
        }
        .gallery-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 10px; margin-top: 18px; }
        .gallery-grid img { width: 100%; height: 120px; object-fit: cover; border-radius: 10px; cursor: pointer; border: 1px solid var(--border-color); }

        @media (max-width: 768px) {
            aside { width: 64px; padding: 14px 8px; align-items: center; }
            .brand span, .menu-item span, .stats-card, .sessions-list, .new-chat-btn span { display: none; }
            .menu-item { justify-content: center; padding: 11px; }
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
            <button type="button" id="login-submit-btn" onclick="doInstantLogin()">ورود به سامانه</button>
        </div>
    </div>

    <div id="camera-modal">
        <video id="camera-stream" autoplay playsinline></video>
        <div class="camera-actions">
            <button type="button" class="send-btn" onclick="capturePhoto()">ثبت عکس</button>
            <button type="button" class="send-btn" style="background: #ef4444;" onclick="closeCamera()">بستن</button>
        </div>
    </div>

    <aside id="sidebar" class="hidden">
        <div class="brand">
            <div class="ai-quantum-logo"></div>
            <span>هوش مصنوعی آرین</span>
        </div>
        <button type="button" class="new-chat-btn" onclick="createNewSession()">
            <span>+ گفتگوی جدید</span>
        </button>
        <div class="sessions-list" id="sessions-list"></div>
        <ul class="menu-list">
            <li class="menu-item active" id="nav-chat" onclick="switchTab('chat', this)"><span>💬 چت هوشمند</span></li>
            <li class="menu-item" id="nav-image" onclick="switchTab('image', this)"><span>🎨 استودیوی تصویر</span></li>
            <div class="menu-divider"></div>
            <li class="menu-item" onclick="exportChatText()"><span>📄 خروجی متن گفتگو</span></li>
            <li class="menu-item" onclick="clearChatHistory()"><span>🗑️ پاک کردن گفتگو</span></li>
        </ul>
        <div class="stats-card">
            <div>آمار فعالیت شما</div>
            <div class="stats-row"><span>پیام‌ها:</span><span id="stat-texts">0</span></div>
            <div class="stats-row"><span>تصاویر ساخته شده:</span><span id="stat-images">0</span></div>
        </div>
        <div class="menu-item" onclick="location.reload()"><span>🚪 خروج از حساب</span></div>
    </aside>

    <main id="main-app" class="hidden">
        <header>
            <h3 id="current-title" style="font-size: 15.5px;">چت هوشمند و تحلیل</h3>
            <div class="header-controls">
                <input type="text" id="chat-search" class="search-input" placeholder="جستجو در چت..." oninput="filterMessages()">
                <select id="ai-mode" class="mode-select">
                    <option value="general">🧠 دستیار همه‌کاره</option>
                    <option value="coder">💻 برنامه‌نویس حرفه‌ای</option>
                    <option value="teacher">📚 معلم و توضیح ساده</option>
                    <option value="creative">✨ ایده‌پرداز و نویسنده</option>
                    <option value="analyst">📊 تحلیل‌گر دقیق</option>
                </select>
                <button type="button" class="header-icon-btn" onclick="shareAppOrLastReply()">
                    <span>🔗</span> <span class="share-label">اشتراک</span>
                </button>
                <button type="button" class="header-icon-btn" onclick="toggleTheme()" title="تغییر تم">
                    <span id="theme-icon">☀️</span>
                </button>
                <div class="user-badge">👤 <span id="display-name">کاربر</span></div>
            </div>
        </header>

        <div id="pinned-bar" class="pinned-bar hidden">
            <div class="pinned-text" id="pinned-text">📌 پیام پین‌شده: </div>
            <button type="button" class="session-del" onclick="clearPinned()">✕</button>
        </div>

        <div id="chat-tab" class="content-area active">
            <div class="chat-box" id="chat-box">
                <div class="welcome-box" id="welcome-box">
                    <h2>سلام! چطور می‌توانم کمکتان کنم؟</h2>
                    <p>چند عکس بفرستید، با صدا تایپ کنید یا از پیشنهادهای زیر شروع کنید:</p>
                    <div class="quick-prompts">
                        <div class="prompt-chip" onclick="useQuickPrompt('این تصاویر را با هم مقایسه کن و نکات مهمشان را بگو.')">مقایسه و تحلیل چند تصویر</div>
                        <div class="prompt-chip" onclick="useQuickPrompt('یک ایده خلاقانه برای کسب‌وکار یا تولید محتوا به من بده.')">ایده‌پردازی خلاقانه</div>
                        <div class="prompt-chip" onclick="useQuickPrompt('این متن یا کد را بررسی کن و نسخه بهینه‌ترش را بنویس:')">بررسی و اصلاح کد یا متن</div>
                        <div class="prompt-chip" onclick="useQuickPrompt('یک برنامه روزانه منظم برای مطالعه و کار به من پیشنهاد بده.')">برنامه‌ریزی روزانه</div>
                    </div>
                </div>
            </div>

            <div class="chat-input-wrapper">
                <div class="status-hint">
                    <span id="voice-status">آماده دریافت پیام یا صدا</span>
                    <button type="button" style="background:none;border:none;color:var(--text-muted);cursor:pointer;font-size:11.5px;" onclick="stopSpeaking()">⏹ توقف خواندن</button>
                </div>
                <div id="preview-box" class="preview-container hidden"></div>
                <div class="chat-input-area">
                    <input type="file" id="file-input" accept="image/*" multiple class="hidden" onchange="handleFileSelect(event)">
                    <button type="button" class="icon-btn" title="آپلود تصویر" onclick="document.getElementById('file-input').click()">📎</button>
                    <button type="button" class="icon-btn" title="دوربین" onclick="openCamera()">📷</button>
                    <button type="button" class="icon-btn" id="mic-btn" title="ویس" onclick="toggleVoiceInput()">🎤</button>
                    <textarea id="user-msg" rows="1" placeholder="پیام خود را بنویسید..." oninput="autoResize(this)" onkeydown="handleKeyDown(event)"></textarea>
                    <button type="button" class="send-btn" onclick="sendMessage()">ارسال</button>
                </div>
            </div>
        </div>

        <div id="image-tab" class="content-area">
            <div class="image-studio">
                <div class="studio-card">
                    <h2 style="margin-bottom: 8px; font-size: 19px;">🎨 استودیوی تولید تصویر پیشرفته</h2>
                    <p style="color: var(--text-muted); margin-bottom: 14px; font-size: 13px;">ایده را به فارسی بنویسید، سبک و نسبت تصویر را انتخاب کنید:</p>
                    <input type="text" id="img-prompt" placeholder="مثلاً: یک فضانورد ایرانی روی مریخ در غروب آفتاب...">
                    <div class="style-pills" id="style-pills">
                        <div class="style-pill active" data-style="photorealistic, ultra detailed, 8k, cinematic lighting" onclick="selectStyle(this)">واقع‌گرایانه</div>
                        <div class="style-pill" data-style="anime style, vibrant colors, studio ghibli inspired, detailed" onclick="selectStyle(this)">انیمه</div>
                        <div class="style-pill" data-style="3d render, unreal engine 5, octane render, smooth lighting" onclick="selectStyle(this)">سه‌بعدی (3D)</div>
                        <div class="style-pill" data-style="cyberpunk, neon lights, futuristic city, sci-fi" onclick="selectStyle(this)">سایبرپانک</div>
                        <div class="style-pill" data-style="digital oil painting, artistic brushstrokes, masterpiece" onclick="selectStyle(this)">نقاشی دیجیتال</div>
                    </div>
                    <div class="style-pills" id="ratio-pills">
                        <div class="style-pill active" data-w="1024" data-h="1024" onclick="selectRatio(this)">مربعی (1:1)</div>
                        <div class="style-pill" data-w="768" data-h="1280" onclick="selectRatio(this)">عمودی / استوری</div>
                        <div class="style-pill" data-w="1280" data-h="768" onclick="selectRatio(this)">افقی / والپیپر</div>
                    </div>
                    <button type="button" class="studio-btn" onclick="generateImage()">ساخت و رندر تصویر</button>
                    <div id="image-result"></div>
                    <div class="gallery-grid" id="image-gallery"></div>
                </div>
            </div>
        </div>
    </main>

    <script>
        var currentUserPhone = "";
        var currentUserName = "";
        var currentSessionId = "default";
        var selectedBase64Images = [];
        var mediaStream = null;
        var selectedImgStyle = "photorealistic, ultra detailed, 8k, cinematic lighting";
        var selectedImgW = 1024;
        var selectedImgH = 1024;
        var recognition = null;
        var isRecording = false;
        var lastBotPlainText = "";

        function stripKeyFooter(txt) {
            var s = String(txt || "");
            var idx = s.indexOf("کلید ");
            if (idx !== -1) s = s.slice(0, idx);
            return s.trim();
        }

        function doInstantLogin() {
            var nameEl = document.getElementById("name-input");
            var phoneEl = document.getElementById("phone-input");
            var name = (nameEl && nameEl.value ? nameEl.value : "").trim() || "کاربر";
            var phone = (phoneEl && phoneEl.value ? phoneEl.value : "").trim() || "09000000000";

            currentUserName = name;
            currentUserPhone = phone;

            var disp = document.getElementById("display-name");
            if (disp) disp.innerText = name;

            var loginEl = document.getElementById("login-container");
            var sideEl = document.getElementById("sidebar");
            var mainEl = document.getElementById("main-app");
            if (loginEl) loginEl.classList.add("hidden");
            if (sideEl) sideEl.classList.remove("hidden");
            if (mainEl) mainEl.classList.remove("hidden");

            renderSessions([{ id: "default", title: "گفتگوی اول" }]);

            try {
                fetch("/api/login", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ name: name, phone: phone })
                })
                .then(function(r) { return r.json(); })
                .then(function(d) {
                    if (d) {
                        var st = document.getElementById("stat-texts");
                        var si = document.getElementById("stat-images");
                        if (st) st.innerText = d.text_count || 0;
                        if (si) si.innerText = d.image_count || 0;
                    }
                    loadSessions();
                })
                .catch(function() {});
            } catch (e) {}
        }

        if ("serviceWorker" in navigator) {
            navigator.serviceWorker.getRegistrations().then(function(regs) {
                regs.forEach(function(reg) { reg.unregister(); });
            }).catch(function() {});
        }

        function setStatus(msg) {
            var el = document.getElementById("voice-status");
            if (el) el.innerText = msg;
        }

        function shareContent(title, text, url) {
            if (navigator.share) {
                navigator.share({ title: title, text: text, url: url || window.location.href }).catch(function() {});
            } else {
                var payload = [title, text, url || window.location.href].filter(Boolean).join("\n");
                if (navigator.clipboard && navigator.clipboard.writeText) {
                    navigator.clipboard.writeText(payload).then(function() {
                        alert("متن و لینک در کلیپ‌بورد کپی شد.");
                    });
                }
            }
        }

        function shareAppOrLastReply() {
            var shareText = lastBotPlainText ? lastBotPlainText.slice(0, 500) : "سامانه هوش مصنوعی آرین";
            shareContent("هوش مصنوعی آرین", shareText, window.location.href);
        }

        function toggleTheme() {
            document.body.classList.toggle("light-theme");
            var icon = document.getElementById("theme-icon");
            if (icon) icon.innerText = document.body.classList.contains("light-theme") ? "🌙" : "☀️";
        }

        function autoResize(el) {
            el.style.height = "auto";
            el.style.height = Math.min(el.scrollHeight, 130) + "px";
        }

        function handleKeyDown(e) {
            if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
            }
        }

        function useQuickPrompt(text) {
            var input = document.getElementById("user-msg");
            input.value = text;
            input.focus();
            autoResize(input);
        }

        function selectStyle(el) {
            document.querySelectorAll("#style-pills .style-pill").forEach(function(p) { p.classList.remove("active"); });
            el.classList.add("active");
            selectedImgStyle = el.getAttribute("data-style");
        }

        function selectRatio(el) {
            document.querySelectorAll("#ratio-pills .style-pill").forEach(function(p) { p.classList.remove("active"); });
            el.classList.add("active");
            selectedImgW = parseInt(el.getAttribute("data-w"), 10) || 1024;
            selectedImgH = parseInt(el.getAttribute("data-h"), 10) || 1024;
        }

        function stopSpeaking() {
            if ("speechSynthesis" in window) {
                window.speechSynthesis.cancel();
            }
            setStatus("خواندن صوتی متوقف شد");
        }

        function speakText(rawOrPlain) {
            if (!("speechSynthesis" in window)) {
                alert("مرورگر شما از خواندن صوتی پشتیبانی نمی‌کند.");
                return;
            }
            window.speechSynthesis.cancel();
            var cleanText = stripKeyFooter(rawOrPlain);
            if (!cleanText) return;

            var utter = new SpeechSynthesisUtterance(cleanText);
            var voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
            var faVoice = voices.find(function(v) { return v.lang && v.lang.toLowerCase().indexOf("fa") === 0; });
            if (faVoice) {
                utter.voice = faVoice;
                utter.lang = faVoice.lang;
            } else {
                utter.lang = "fa-IR";
            }
            utter.onstart = function() { setStatus("در حال خواندن پیام..."); };
            utter.onend = function() { setStatus("آماده دریافت پیام یا صدا"); };
            utter.onerror = function() { setStatus("خطا در پخش صوت"); };
            window.speechSynthesis.speak(utter);
        }

        function toggleVoiceInput() {
            var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
            if (!SR) {
                alert("این مرورگر از تشخیص گفتار پشتیبانی نمی‌کند. در Chrome یا Edge باز کنید.");
                return;
            }
            var micBtn = document.getElementById("mic-btn");
            if (isRecording && recognition) {
                try { recognition.stop(); } catch (e) {}
                isRecording = false;
                micBtn.classList.remove("recording");
                setStatus("ضبط صدا متوقف شد");
                return;
            }
            try {
                recognition = new SR();
                recognition.lang = "fa-IR";
                recognition.interimResults = true;
                var input = document.getElementById("user-msg");
                var baseText = input.value;

                recognition.onstart = function() {
                    isRecording = true;
                    micBtn.classList.add("recording");
                    setStatus("در حال گوش دادن... صحبت کنید");
                };
                recognition.onresult = function(event) {
                    var finalT = "";
                    var interimT = "";
                    for (var i = event.resultIndex; i < event.results.length; i++) {
                        var t = event.results[i][0].transcript;
                        if (event.results[i].isFinal) finalT += t + " ";
                        else interimT += t;
                    }
                    input.value = ((baseText ? baseText + " " : "") + finalT + interimT).trim();
                    autoResize(input);
                };
                recognition.onerror = function(ev) {
                    isRecording = false;
                    micBtn.classList.remove("recording");
                    setStatus("خطای میکروفون: " + (ev && ev.error ? ev.error : "نامشخص"));
                };
                recognition.onend = function() {
                    isRecording = false;
                    micBtn.classList.remove("recording");
                    setStatus("آماده دریافت پیام یا صدا");
                };
                recognition.start();
            } catch (e) {
                isRecording = false;
                micBtn.classList.remove("recording");
                setStatus("امکان شروع ضبط صدا نیست");
            }
        }

        function pinMessage(text) {
            document.getElementById("pinned-text").innerText = "📌 پیام پین‌شده: " + text;
            document.getElementById("pinned-bar").classList.remove("hidden");
        }

        function clearPinned() {
            document.getElementById("pinned-bar").classList.add("hidden");
        }

        function exportChatText() {
            var lines = [];
            document.querySelectorAll("#chat-box .msg-wrapper").forEach(function(w) {
                var who = w.classList.contains("user") ? "کاربر" : "آرین چت";
                var msgEl = w.querySelector(".msg");
                if (msgEl) lines.push(who + ": " + msgEl.innerText.trim());
            });
            if (!lines.length) {
                alert("پیامی برای خروجی گرفتن وجود ندارد.");
                return;
            }
            var blob = new Blob([lines.join("\n\n")], { type: "text/plain;charset=utf-8" });
            var url = URL.createObjectURL(blob);
            var a = document.createElement("a");
            a.href = url;
            a.download = "arian-chat.txt";
            a.click();
            URL.revokeObjectURL(url);
        }

        function switchTab(tabName, element) {
            document.querySelectorAll(".content-area").forEach(function(el) { el.classList.remove("active"); });
            document.querySelectorAll(".menu-item").forEach(function(el) { el.classList.remove("active"); });
            if (tabName === "chat") {
                document.getElementById("chat-tab").classList.add("active");
                document.getElementById("current-title").innerText = "چت هوشمند و تحلیل";
            } else {
                document.getElementById("image-tab").classList.add("active");
                document.getElementById("current-title").innerText = "استودیوی رندر تصویر";
            }
            if (element) element.classList.add("active");
        }

        function compressImageDataUrl(dataUrl, callback) {
            var img = new Image();
            img.onload = function() {
                var maxSide = 1280;
                var w = img.width;
                var h = img.height;
                if (w > maxSide || h > maxSide) {
                    if (w > h) { h = Math.round((h * maxSide) / w); w = maxSide; }
                    else { w = Math.round((w * maxSide) / h); h = maxSide; }
                }
                var canvas = document.createElement("canvas");
                canvas.width = w;
                canvas.height = h;
                canvas.getContext("2d").drawImage(img, 0, 0, w, h);
                callback(canvas.toDataURL("image/jpeg", 0.82));
            };
            img.src = dataUrl;
        }

        function renderPreviews() {
            var previewBox = document.getElementById("preview-box");
            previewBox.innerHTML = "";
            if (!selectedBase64Images.length) {
                previewBox.classList.add("hidden");
                return;
            }
            previewBox.classList.remove("hidden");
            selectedBase64Images.forEach(function(imgData, idx) {
                var thumb = document.createElement("div");
                thumb.className = "preview-thumb";
                thumb.innerHTML = '<img src="' + imgData + '" alt="preview"><button type="button" class="remove-btn" onclick="removeImage(' + idx + ')">✕</button>';
                previewBox.appendChild(thumb);
            });
        }

        function handleFileSelect(event) {
            var files = Array.from(event.target.files || []);
            files.forEach(function(file) {
                if (!file.type || file.type.indexOf("image/") !== 0) return;
                var reader = new FileReader();
                reader.onload = function(e) {
                    compressImageDataUrl(e.target.result, function(compressed) {
                        selectedBase64Images.push(compressed);
                        renderPreviews();
                    });
                };
                reader.readAsDataURL(file);
            });
            event.target.value = "";
        }

        function removeImage(index) {
            selectedBase64Images.splice(index, 1);
            renderPreviews();
        }

        function clearAllImages() {
            selectedBase64Images = [];
            renderPreviews();
        }

        function openCamera() {
            var modal = document.getElementById("camera-modal");
            var video = document.getElementById("camera-stream");
            modal.style.display = "flex";
            navigator.mediaDevices.getUserMedia({ video: true, audio: false })
                .then(function(stream) { mediaStream = stream; video.srcObject = stream; })
                .catch(function() { alert("دسترسی به دوربین امکان‌پذیر نیست."); modal.style.display = "none"; });
        }

        function closeCamera() {
            if (mediaStream) mediaStream.getTracks().forEach(function(t) { t.stop(); });
            document.getElementById("camera-modal").style.display = "none";
        }

        function capturePhoto() {
            var video = document.getElementById("camera-stream");
            var canvas = document.createElement("canvas");
            canvas.width = video.videoWidth;
            canvas.height = video.videoHeight;
            canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
            compressImageDataUrl(canvas.toDataURL("image/jpeg", 0.85), function(compressed) {
                selectedBase64Images.push(compressed);
                renderPreviews();
            });
            closeCamera();
        }

        function appendBotMessage(chatBox, rawReply) {
            var wrapper = document.createElement("div");
            wrapper.className = "msg-wrapper bot";
            var msgDiv = document.createElement("div");
            msgDiv.className = "msg bot-msg";
            msgDiv.innerHTML = String(rawReply || "").split("\n").join("<br>");
            lastBotPlainText = stripKeyFooter(msgDiv.innerText);

            var actions = document.createElement("div");
            actions.className = "msg-actions";

            var copyBtn = document.createElement("button");
            copyBtn.type = "button";
            copyBtn.innerText = "📋 کپی";
            copyBtn.onclick = function() {
                if (navigator.clipboard) navigator.clipboard.writeText(msgDiv.innerText);
                copyBtn.innerText = "✓ کپی شد";
            };

            var speakBtn = document.createElement("button");
            speakBtn.type = "button";
            speakBtn.innerText = "🔊 خواندن";
            speakBtn.onclick = function() { speakText(msgDiv.innerText); };

            var shareBtn = document.createElement("button");
            shareBtn.type = "button";
            shareBtn.innerText = "🔗 اشتراک";
            shareBtn.onclick = function() { shareContent("پاسخ هوش مصنوعی آرین", msgDiv.innerText.slice(0, 600), window.location.href); };

            var pinBtn = document.createElement("button");
            pinBtn.type = "button";
            pinBtn.innerText = "📌 پین";
            pinBtn.onclick = function() { pinMessage(msgDiv.innerText.trim()); };

            actions.appendChild(copyBtn);
            actions.appendChild(speakBtn);
            actions.appendChild(shareBtn);
            actions.appendChild(pinBtn);
            wrapper.appendChild(msgDiv);
            wrapper.appendChild(actions);
            chatBox.appendChild(wrapper);
        }

        function renderSessions(sessions) {
            var list = document.getElementById("sessions-list");
            if (!list) return;
            list.innerHTML = "";
            sessions.forEach(function(s) {
                var item = document.createElement("div");
                item.className = "session-item" + (s.id === currentSessionId ? " active" : "");
                item.innerHTML = '<span class="session-title" onclick="selectSession(\'' + s.id + '\')">' + s.title + '</span><button type="button" class="session-del" onclick="deleteSession(\'' + s.id + '\', event)">✕</button>';
                list.appendChild(item);
            });
        }

        function loadSessions() {
            fetch("/api/sessions", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ phone: currentUserPhone })
            })
            .then(function(r) { return r.json(); })
            .then(function(data) {
                if (data && Array.isArray(data.sessions) && data.sessions.length > 0) {
                    var exists = data.sessions.some(function(s) { return s.id === currentSessionId; });
                    if (!exists) currentSessionId = data.sessions[0].id;
                    renderSessions(data.sessions);
                }
                loadChatHistory();
            })
            .catch(function() {});
        }

        function createNewSession() {
            var newId = "chat-" + Date.now();
            currentSessionId = newId;
            switchTab("chat", document.getElementById("nav-chat"));
            fetch("/api/sessions/create", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ phone: currentUserPhone, session_id: newId, title: "گفتگوی جدید" })
            }).then(function() { loadSessions(); }).catch(function() {});
        }

        function selectSession(sid) {
            currentSessionId = sid;
            switchTab("chat", document.getElementById("nav-chat"));
            loadSessions();
        }

        function deleteSession(sid, ev) {
            ev.stopPropagation();
            fetch("/api/sessions/delete", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ phone: currentUserPhone, session_id: sid })
            }).then(function() {
                if (currentSessionId === sid) currentSessionId = "default";
                loadSessions();
            }).catch(function() {});
        }

        function filterMessages() {
            var q = (document.getElementById("chat-search").value || "").trim().toLowerCase();
            document.querySelectorAll("#chat-box .msg-wrapper").forEach(function(w) {
                if (!q) w.classList.remove("hidden");
                else w.classList.toggle("hidden", (w.innerText || "").toLowerCase().indexOf(q) === -1);
            });
        }

        function loadChatHistory() {
            fetch("/api/get_history", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ phone: currentUserPhone, session_id: currentSessionId })
            })
            .then(function(r) { return r.json(); })
            .then(function(data) {
                var chatBox = document.getElementById("chat-box");
                if (data && data.status === "success" && Array.isArray(data.history) && data.history.length > 0) {
                    chatBox.innerHTML = "";
                    data.history.forEach(function(item) {
                        if (item.role === "user") {
                            chatBox.innerHTML += '<div class="msg-wrapper user"><div class="msg user-msg">' + item.content + '</div></div>';
                        } else {
                            appendBotMessage(chatBox, item.content);
                        }
                    });
                    chatBox.scrollTop = chatBox.scrollHeight;
                }
            })
            .catch(function() {});
        }

        function clearChatHistory() {
            fetch("/api/clear_history", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ phone: currentUserPhone, session_id: currentSessionId })
            }).then(function() {
                document.getElementById("chat-box").innerHTML = '<div class="msg-wrapper bot"><div class="msg bot-msg">تاریخچه این گفتگو پاک شد.</div></div>';
            }).catch(function() {});
        }

        function sendMessage() {
            var input = document.getElementById("user-msg");
            var chatBox = document.getElementById("chat-box");
            var text = (input.value || "").trim();
            if (!text && !selectedBase64Images.length) return;

            var welcomeBox = document.getElementById("welcome-box");
            if (welcomeBox) welcomeBox.remove();

            var currentImgs = selectedBase64Images.slice();
            var imgsHtml = currentImgs.length > 0
                ? '<div class="msg-images">' + currentImgs.map(function(src) { return '<img src="' + src + '">'; }).join("") + '</div>'
                : "";

            var safeText = text.split("\n").join("<br>");
            chatBox.innerHTML += '<div class="msg-wrapper user"><div class="msg user-msg">' + safeText + imgsHtml + '</div></div>';
            input.value = "";
            input.style.height = "44px";
            clearAllImages();

            var typingId = "typing-" + Date.now();
            chatBox.innerHTML += '<div id="' + typingId + '" class="msg-wrapper bot"><div class="msg bot-msg">در حال پردازش...</div></div>';
            chatBox.scrollTop = chatBox.scrollHeight;

            fetch("/api/chat", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    phone: currentUserPhone,
                    session_id: currentSessionId,
                    message: text,
                    images: currentImgs,
                    mode: document.getElementById("ai-mode").value
                })
            })
            .then(function(r) { return r.json(); })
            .then(function(data) {
                var typingEl = document.getElementById(typingId);
                if (typingEl) typingEl.remove();
                if (data && data.status === "success") {
                    appendBotMessage(chatBox, data.reply);
                    var statEl = document.getElementById("stat-texts");
                    statEl.innerText = parseInt(statEl.innerText || "0", 10) + 1;
                    chatBox.scrollTop = chatBox.scrollHeight;
                    loadSessions();
                } else {
                    chatBox.innerHTML += '<div class="msg-wrapper bot"><div class="msg bot-msg" style="color:#f87171;">خطا: ' + ((data && data.message) || "نامشخص") + '</div></div>';
                }
            })
            .catch(function() {
                var typingEl = document.getElementById(typingId);
                if (typingEl) typingEl.remove();
                chatBox.innerHTML += '<div class="msg-wrapper bot"><div class="msg bot-msg" style="color:#f87171;">خطا در ارتباط با سرور.</div></div>';
            });
        }

        function generateImage() {
            var prompt = (document.getElementById("img-prompt").value || "").trim();
            var resultDiv = document.getElementById("image-result");
            if (!prompt) return;
            resultDiv.innerHTML = "<p style='color: var(--text-muted); margin-top: 15px;'>در حال رندر تصویر...</p>";

            fetch("/api/image", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    prompt: prompt,
                    style: selectedImgStyle,
                    width: selectedImgW,
                    height: selectedImgH,
                    phone: currentUserPhone
                })
            })
            .then(function(r) { return r.json(); })
            .then(function(data) {
                if (data && data.status === "success") {
                    resultDiv.innerHTML = '<img src="' + data.image_url + '" alt="Rendered Image" /><br><a href="' + data.image_url + '" target="_blank" download="arian-ai-image.png" class="download-img-btn">باز کردن و دانلود تصویر</a>';
                    var gallery = document.getElementById("image-gallery");
                    var thumb = document.createElement("img");
                    thumb.src = data.image_url;
                    thumb.onclick = function() {
                        resultDiv.innerHTML = '<img src="' + data.image_url + '" alt="Rendered Image" /><br><a href="' + data.image_url + '" target="_blank" download="arian-ai-image.png" class="download-img-btn">باز کردن و دانلود تصویر</a>';
                    };
                    gallery.prepend(thumb);
                    var statEl = document.getElementById("stat-images");
                    statEl.innerText = parseInt(statEl.innerText || "0", 10) + 1;
                } else {
                    resultDiv.innerHTML = "<p style='color:#f87171;'>خطا در تولید تصویر.</p>";
                }
            });
        }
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

        reply = get_gemini_model_and_chat(gemini_history, message, pil_images, mode=mode)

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
