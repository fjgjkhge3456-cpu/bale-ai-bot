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


def init_db():
    conn = sqlite3.connect("database.db", check_same_thread=False)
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
    cursor.execute("PRAGMA table_info(chat_history)")
    cols = [c[1] for c in cursor.fetchall()]
    if "session_id" not in cols:
        cursor.execute("ALTER TABLE chat_history ADD COLUMN session_id TEXT DEFAULT 'default'")
    conn.commit()
    conn.close()


init_db()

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
    sw_code = """
    const CACHE_NAME = 'arian-chat-v3';
    self.addEventListener('install', (e) => {
        e.waitUntil(
            caches.open(CACHE_NAME).then((cache) => cache.addAll(['/']).catch(() => {}))
        );
        self.skipWaiting();
    });
    self.addEventListener('activate', (e) => {
        e.waitUntil(
            caches.keys().then((keys) => Promise.all(
                keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))
            )).then(() => clients.claim())
        );
    });
    self.addEventListener('fetch', (e) => {
        if (e.request.method !== 'GET') return;
        const url = new URL(e.request.url);
        if (url.origin === location.origin && url.pathname === '/') {
            e.respondWith(
                fetch(e.request).then((res) => {
                    const copy = res.clone();
                    caches.open(CACHE_NAME).then((c) => c.put(e.request, copy)).catch(() => {});
                    return res;
                }).catch(() => caches.match(e.request).then((r) => r || Response.error()))
            );
            return;
        }
        if (url.hostname.includes('cdnjs.cloudflare.com') || url.hostname.includes('cdn.jsdelivr.net')) {
            e.respondWith(
                caches.match(e.request).then((cached) => cached || fetch(e.request).then((res) => {
                    const copy = res.clone();
                    caches.open(CACHE_NAME).then((c) => c.put(e.request, copy)).catch(() => {});
                    return res;
                }).catch(() => Response.error()))
            );
        }
    });
    """
    return app.response_class(sw_code, mimetype="application/javascript")


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>هوش مصنوعی پیشرفته آرین</title>
    <link rel="manifest" href="/manifest.json">
    <meta name="theme-color" content="#6366f1">
    <link rel="preconnect" href="https://cdnjs.cloudflare.com" crossorigin>
    <link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css" rel="stylesheet">
    <link href="https://cdn.jsdelivr.net/gh/rastikerdar/vazirmatn@v33.003/Vazirmatn-font-face.css" rel="stylesheet" media="print" onload="this.media='all'">
    <script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js" defer></script>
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
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Vazirmatn', 'Segoe UI', Tahoma, sans-serif; }
        body { background-color: var(--bg-color); color: var(--text-main); height: 100vh; display: flex; overflow: hidden; }

        #login-container {
            position: fixed; top: 0; left: 0; width: 100%; height: 100%;
            background: radial-gradient(circle at top, rgba(99, 102, 241, 0.18), rgba(9, 13, 22, 0.97));
            display: flex; justify-content: center; align-items: center; z-index: 1000; padding: 16px;
        }
        .login-card {
            background: var(--card-bg); padding: 36px 30px; border-radius: 22px; width: 100%; max-width: 420px;
            box-shadow: 0 20px 45px rgba(0,0,0,0.55); border: 1px solid var(--border-color); text-align: center;
        }
        .login-card h2 { margin-bottom: 10px; color: var(--text-main); font-size: 22px; }
        .login-card input {
            width: 100%; padding: 13px 15px; margin: 9px 0; background: var(--input-bg); border: 1px solid var(--border-color);
            border-radius: 12px; color: var(--text-main); font-size: 14.5px; outline: none;
        }
        .login-card input:focus { border-color: var(--accent-color); }
        .login-card button {
            width: 100%; padding: 14px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none;
            border-radius: 12px; font-size: 15.5px; font-weight: bold; cursor: pointer; margin-top: 14px;
        }

        aside {
            width: 285px; background: var(--sidebar-bg); border-left: 1px solid var(--border-color);
            display: flex; flex-direction: column; padding: 18px 14px; flex-shrink: 0;
        }
        .brand { font-size: 16.5px; font-weight: 800; color: var(--text-main); margin-bottom: 14px; display: flex; align-items: center; gap: 10px; padding: 0 4px; }
        .ai-quantum-logo {
            width: 40px; height: 40px;
            background: radial-gradient(circle, #3b82f6 0%, #1e1b4b 85%);
            border-radius: 12px; display: flex; align-items: center; justify-content: center;
            box-shadow: 0 0 18px rgba(59, 130, 246, 0.6); border: 1.5px solid #a855f7;
            position: relative; flex-shrink: 0;
        }
        .ai-quantum-logo::after {
            content: ''; position: absolute; width: 8px; height: 8px;
            background: #ffffff; border-radius: 50%; box-shadow: 0 0 10px #ffffff;
        }

        .new-chat-btn {
            width: 100%; padding: 11px 14px; background: var(--accent-color); color: white; border: none;
            border-radius: 12px; font-size: 13.5px; font-weight: bold; cursor: pointer;
            display: flex; align-items: center; justify-content: center; gap: 8px; margin-bottom: 12px;
        }
        .new-chat-btn:hover { background: var(--accent-hover); }

        .sessions-list {
            display: flex; flex-direction: column; gap: 5px; max-height: 160px; overflow-y: auto; margin-bottom: 10px; padding-left: 2px;
        }
        .session-item {
            padding: 9px 11px; border-radius: 10px; background: var(--input-bg); border: 1px solid transparent;
            color: var(--text-muted); font-size: 12.5px; cursor: pointer; display: flex; align-items: center; justify-content: space-between; gap: 8px;
        }
        .session-item.active { border-color: var(--accent-color); color: var(--text-main); background: var(--accent-soft); }
        .session-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; }
        .session-del { background: transparent; border: none; color: var(--text-muted); cursor: pointer; font-size: 11px; padding: 2px 4px; }
        .session-del:hover { color: #ef4444; }

        .menu-list { list-style: none; display: flex; flex-direction: column; gap: 6px; flex-grow: 1; }
        .menu-item {
            padding: 11px 13px; border-radius: 12px; cursor: pointer; display: flex; align-items: center; gap: 11px;
            color: var(--text-muted); font-size: 13.5px; font-weight: 500;
        }
        .menu-item:hover { background: var(--accent-soft); color: var(--text-main); }
        .menu-item.active { background: var(--accent-color); color: white; }
        .menu-divider { height: 1px; background: var(--border-color); margin: 6px 0; }

        .stats-card {
            background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 14px;
            padding: 11px; margin-bottom: 8px; font-size: 12px; color: var(--text-muted);
        }
        .stats-row { display: flex; justify-content: space-between; margin-top: 5px; color: var(--text-main); font-weight: 600; }

        main { flex-grow: 1; display: flex; flex-direction: column; height: 100%; background: var(--bg-color); min-width: 0; }
        header {
            padding: 12px 20px; border-bottom: 1px solid var(--border-color); display: flex;
            justify-content: space-between; align-items: center; gap: 10px; background: var(--sidebar-bg);
        }
        .header-controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .search-input {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color);
            padding: 7px 12px; border-radius: 10px; font-size: 12.5px; outline: none; width: 145px;
        }
        .search-input:focus { border-color: var(--accent-color); width: 175px; }
        .mode-select {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color);
            padding: 7px 10px; border-radius: 10px; font-size: 12.5px; outline: none;
        }
        .header-icon-btn {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color);
            height: 36px; min-width: 36px; padding: 0 10px; border-radius: 10px; cursor: pointer;
            display: flex; align-items: center; justify-content: center; gap: 6px; font-size: 12.5px;
        }
        .header-icon-btn:hover { border-color: var(--accent-color); color: var(--accent-color); }
        .user-badge { background: var(--input-bg); padding: 6px 12px; border-radius: 20px; font-size: 12.5px; border: 1px solid var(--border-color); display: flex; align-items: center; gap: 7px; }

        .pinned-bar {
            background: var(--accent-soft); border-bottom: 1px solid var(--border-color);
            padding: 8px 20px; font-size: 12.5px; display: flex; align-items: center; justify-content: space-between; gap: 10px;
        }
        .pinned-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-main); }

        .content-area { flex-grow: 1; display: none; overflow: hidden; }
        .content-area.active { display: flex; flex-direction: column; }

        .chat-box { flex-grow: 1; overflow-y: auto; padding: 20px; display: flex; flex-direction: column; gap: 15px; }
        .welcome-box { max-width: 700px; margin: auto; text-align: center; padding: 20px; }
        .welcome-box h2 { font-size: 21px; margin-bottom: 8px; }
        .welcome-box p { color: var(--text-muted); font-size: 13.5px; margin-bottom: 20px; }
        .quick-prompts { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; text-align: right; }
        .prompt-chip {
            background: var(--sidebar-bg); border: 1px solid var(--border-color); padding: 12px 14px;
            border-radius: 14px; cursor: pointer; font-size: 13px; color: var(--text-main);
            display: flex; align-items: center; gap: 10px;
        }
        .prompt-chip:hover { border-color: var(--accent-color); background: var(--accent-soft); }
        .prompt-chip i { color: var(--accent-color); font-size: 15px; }

        .msg-wrapper { display: flex; flex-direction: column; max-width: 80%; }
        .msg-wrapper.user { align-self: flex-start; }
        .msg-wrapper.bot { align-self: flex-end; }
        .msg { padding: 13px 17px; border-radius: 16px; line-height: 1.75; font-size: 14.5px; word-wrap: break-word; }
        .user-msg { background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border-bottom-left-radius: 4px; }
        .bot-msg { background: var(--bot-bubble); color: var(--text-main); border-bottom-right-radius: 4px; border: 1px solid var(--border-color); }

        .bot-msg pre {
            background: #070b14; color: #e2e8f0; padding: 11px 13px; border-radius: 10px;
            overflow-x: auto; direction: ltr; text-align: left; margin: 8px 0; font-size: 13px; border: 1px solid #1e293b;
        }
        .bot-msg code { font-family: Consolas, monospace; background: rgba(99, 102, 241, 0.15); padding: 2px 5px; border-radius: 5px; font-size: 12.5px; }
        .bot-msg pre code { background: transparent; padding: 0; }

        .msg-actions { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; opacity: 0.9; }
        .msg-actions button {
            background: transparent; border: none; color: var(--text-muted); font-size: 12px; cursor: pointer;
            padding: 3px 7px; border-radius: 6px; display: flex; align-items: center; gap: 4px;
        }
        .msg-actions button:hover { background: var(--accent-soft); color: var(--accent-color); }

        .msg-images { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
        .msg-images img { max-width: 175px; max-height: 175px; object-fit: cover; border-radius: 10px; }

        .status-hint {
            font-size: 12px; color: var(--text-muted); margin-bottom: 8px; display: flex; align-items: center; justify-content: space-between;
        }

        .chat-input-wrapper { background: var(--sidebar-bg); border-top: 1px solid var(--border-color); padding: 12px 18px; }
        .preview-container { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; align-items: center; }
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
            border-radius: 12px; cursor: pointer; display: flex; align-items: center; justify-content: center; font-size: 16px; flex-shrink: 0;
        }
        .icon-btn.recording { background: #ef4444; border-color: #ef4444; color: white; }
        .send-btn {
            padding: 0 20px; height: 44px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none;
            border-radius: 12px; cursor: pointer; font-weight: bold; display: flex; align-items: center; gap: 7px; flex-shrink: 0;
        }

        #install-btn { background: linear-gradient(135deg, #10b981, #059669); color: white; }

        #camera-modal { display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.85); z-index: 2000; justify-content: center; align-items: center; flex-direction: column; padding: 16px; }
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
        .style-pill.active, .style-pill:hover { background: var(--accent-color); color: white; border-color: var(--accent-color); }
        .studio-btn { width: 100%; padding: 13px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none; border-radius: 12px; font-weight: bold; font-size: 15px; cursor: pointer; }
        #image-result { margin-top: 20px; }
        #image-result img { max-width: 100%; border-radius: 16px; }
        .download-img-btn {
            display: inline-flex; align-items: center; gap: 8px; margin-top: 12px; padding: 9px 18px;
            background: #10b981; color: white; text-decoration: none; border-radius: 10px; font-size: 13.5px; font-weight: bold;
        }
        .gallery-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 10px; margin-top: 18px; }
        .gallery-grid img { width: 100%; height: 120px; object-fit: cover; border-radius: 10px; cursor: pointer; border: 1px solid var(--border-color); }

        @media (max-width: 768px) {
            aside { width: 66px; padding: 14px 8px; align-items: center; }
            .brand span, .menu-item span, .stats-card, .sessions-list, .new-chat-btn span { display: none; }
            .new-chat-btn { padding: 10px; }
            .menu-item { justify-content: center; padding: 11px; }
            .msg-wrapper { max-width: 92%; }
            .send-btn span { display: none; }
            .send-btn { padding: 0 13px; }
            .user-badge span, .search-input, .share-label { display: none; }
        }

        .hidden { display: none !important; }
    </style>
</head>
<body>

    <div id="login-container">
        <div class="login-card">
            <div style="display: flex; justify-content: center; margin-bottom: 14px;">
                <div class="ai-quantum-logo" style="width: 68px; height: 68px;"></div>
            </div>
            <h2>ورود به هوش مصنوعی آرین</h2>
            <p style="color: var(--text-muted); margin-bottom: 18px; font-size: 13.5px;">نام و شماره تلفن خود را وارد کنید</p>
            <input type="text" id="name-input" placeholder="نام و نام خانوادگی">
            <input type="text" id="phone-input" placeholder="شماره تلفن (مثلا 09123456789)">
            <button type="button" id="login-submit-btn">ورود به سامانه 🚀</button>
        </div>
    </div>

    <div id="camera-modal">
        <video id="camera-stream" autoplay playsinline></video>
        <div class="camera-actions">
            <button type="button" class="send-btn" onclick="capturePhoto()"><i class="fa-solid fa-camera"></i> <span>ثبت عکس</span></button>
            <button type="button" class="send-btn" style="background: #ef4444;" onclick="closeCamera()"><span>بستن</span></button>
        </div>
    </div>

    <aside id="sidebar" class="hidden">
        <div class="brand">
            <div class="ai-quantum-logo"></div>
            <span>هوش مصنوعی آرین</span>
        </div>
        <button type="button" class="new-chat-btn" onclick="createNewSession()">
            <i class="fa-solid fa-plus"></i> <span>گفتگوی جدید</span>
        </button>
        <div class="sessions-list" id="sessions-list"></div>
        <ul class="menu-list">
            <li class="menu-item active" id="nav-chat" onclick="switchTab('chat', this)"><i class="fa-solid fa-comments"></i> <span>چت هوشمند</span></li>
            <li class="menu-item" id="nav-image" onclick="switchTab('image', this)"><i class="fa-solid fa-wand-magic-sparkles"></i> <span>استودیوی تصویر</span></li>
            <div class="menu-divider"></div>
            <li class="menu-item" onclick="exportChatText()"><i class="fa-solid fa-file-export"></i> <span>خروجی متن گفتگو</span></li>
            <li class="menu-item" onclick="clearChatHistory()"><i class="fa-solid fa-trash-can"></i> <span>پاک کردن این گفتگو</span></li>
            <li class="menu-item" id="install-btn" onclick="installApp()"><i class="fa-solid fa-download"></i> <span>نصب اپلیکیشن</span></li>
        </ul>
        <div class="stats-card">
            <div>آمار فعالیت شما</div>
            <div class="stats-row"><span>پیام‌ها:</span><span id="stat-texts">0</span></div>
            <div class="stats-row"><span>تصاویر ساخته شده:</span><span id="stat-images">0</span></div>
        </div>
        <div class="menu-item" onclick="location.reload()"><i class="fa-solid fa-right-from-bracket"></i> <span>خروج از حساب</span></div>
    </aside>

    <main id="main-app" class="hidden">
        <header>
            <div style="display: flex; align-items: center; gap: 10px;">
                <h3 id="current-title" style="font-size: 15.5px;">چت هوشمند و تحلیل</h3>
            </div>
            <div class="header-controls">
                <input type="text" id="chat-search" class="search-input" placeholder="جستجو در چت..." oninput="filterMessages()">
                <select id="ai-mode" class="mode-select">
                    <option value="general">🧠 دستیار همه‌کاره</option>
                    <option value="coder">💻 برنامه‌نویس حرفه‌ای</option>
                    <option value="teacher">📚 معلم و توضیح ساده</option>
                    <option value="creative">✨ ایده‌پرداز و نویسنده</option>
                    <option value="analyst">📊 تحلیل‌گر دقیق</option>
                </select>
                <button type="button" class="header-icon-btn" onclick="shareAppOrLastReply()" title="اشتراک‌گذاری">
                    <i class="fa-solid fa-share-nodes"></i> <span class="share-label">اشتراک</span>
                </button>
                <button type="button" class="header-icon-btn" onclick="toggleTheme()" title="تغییر تم">
                    <i id="theme-icon" class="fa-solid fa-sun"></i>
                </button>
                <div class="user-badge"><i class="fa-solid fa-user-circle" style="color: var(--accent-color);"></i> <span id="display-name">کاربر</span></div>
            </div>
        </header>

        <div id="pinned-bar" class="pinned-bar hidden">
            <div class="pinned-text" id="pinned-text">📌 پیام پین‌شده: </div>
            <button type="button" class="session-del" onclick="clearPinned()" title="برداشتن پین">✕</button>
        </div>

        <div id="chat-tab" class="content-area active">
            <div class="chat-box" id="chat-box">
                <div class="welcome-box" id="welcome-box">
                    <h2>سلام! چطور می‌توانم کمکتان کنم؟</h2>
                    <p>چند عکس بفرستید، با صدا تایپ کنید یا از پیشنهادهای زیر شروع کنید:</p>
                    <div class="quick-prompts">
                        <div class="prompt-chip" onclick="useQuickPrompt('این تصاویر را با هم مقایسه کن و نکات مهمشان را بگو.')">
                            <i class="fa-solid fa-images"></i><span>مقایسه و تحلیل چند تصویر</span>
                        </div>
                        <div class="prompt-chip" onclick="useQuickPrompt('یک ایده خلاقانه برای کسب‌وکار یا تولید محتوا به من بده.')">
                            <i class="fa-solid fa-lightbulb"></i><span>ایده‌پردازی خلاقانه</span>
                        </div>
                        <div class="prompt-chip" onclick="useQuickPrompt('این متن یا کد را بررسی کن و نسخه بهینه‌ترش را بنویس:')">
                            <i class="fa-solid fa-code"></i><span>بررسی و اصلاح کد یا متن</span>
                        </div>
                        <div class="prompt-chip" onclick="useQuickPrompt('یک برنامه روزانه منظم برای مطالعه و کار به من پیشنهاد بده.')">
                            <i class="fa-solid fa-calendar-check"></i><span>برنامه‌ریزی روزانه</span>
                        </div>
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
                    <button type="button" class="icon-btn" title="آپلود چند تصویر" onclick="document.getElementById('file-input').click()"><i class="fa-solid fa-paperclip"></i></button>
                    <button type="button" class="icon-btn" title="دوربین" onclick="openCamera()"><i class="fa-solid fa-camera"></i></button>
                    <button type="button" class="icon-btn" id="mic-btn" title="تایپ صوتی" onclick="toggleVoiceInput()"><i class="fa-solid fa-microphone"></i></button>
                    <textarea id="user-msg" rows="1" placeholder="پیام خود را بنویسید..." oninput="autoResize(this)" onkeydown="handleKeyDown(event)"></textarea>
                    <button type="button" class="send-btn" onclick="sendMessage()"><i class="fa-solid fa-paper-plane"></i> <span>ارسال</span></button>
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
                    <button type="button" class="studio-btn" onclick="generateImage()">ساخت و رندر تصویر 🖼️</button>
                    <div id="image-result"></div>
                    <div class="gallery-grid" id="image-gallery"></div>
                </div>
            </div>
        </div>
    </main>

    <script>
        let currentUserPhone = "";
        let currentUserName = "";
        let currentSessionId = "default";
        let selectedBase64Images = [];
        let mediaStream = null;
        let deferredPrompt = null;
        let selectedImgStyle = "photorealistic, ultra detailed, 8k, cinematic lighting";
        let selectedImgW = 1024;
        let selectedImgH = 1024;
        let recognition = null;
        let isRecording = false;
        let lastBotPlainText = "";

        function setStatus(msg) {
            const el = document.getElementById("voice-status");
            if (el) el.innerText = msg;
        }

        function enterAppUI(name, phone, textCount, imageCount) {
            currentUserPhone = phone;
            currentUserName = name;
            document.getElementById("display-name").innerText = name;
            document.getElementById("stat-texts").innerText = textCount || 0;
            document.getElementById("stat-images").innerText = imageCount || 0;
            document.getElementById("login-container").classList.add("hidden");
            document.getElementById("sidebar").classList.remove("hidden");
            document.getElementById("main-app").classList.remove("hidden");
            loadSessions();
        }

        function loginUser() {
            const name = document.getElementById("name-input").value.trim();
            const phone = document.getElementById("phone-input").value.trim();
            if (!name || !phone) {
                alert("لطفاً نام و شماره تلفن را وارد کنید.");
                return;
            }

            fetch("/api/login", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ name: name, phone: phone })
            })
            .then((res) => res.json())
            .then((data) => {
                if (data && data.status === "success") {
                    enterAppUI(name, phone, data.text_count, data.image_count);
                } else {
                    enterAppUI(name, phone, 0, 0);
                }
            })
            .catch(() => {
                enterAppUI(name, phone, 0, 0);
            });
        }

        window.addEventListener("DOMContentLoaded", () => {
            const btn = document.getElementById("login-submit-btn");
            if (btn) btn.addEventListener("click", loginUser);
        });

        if ("serviceWorker" in navigator) {
            navigator.serviceWorker.register("/sw.js").catch(() => {});
        }

        window.addEventListener("beforeinstallprompt", (e) => {
            e.preventDefault();
            deferredPrompt = e;
            document.getElementById("install-btn").style.display = "flex";
        });

        function installApp() {
            if (deferredPrompt) {
                deferredPrompt.prompt();
                deferredPrompt.userChoice.then(() => { deferredPrompt = null; });
            } else {
                alert("برای نصب روی موبایل: از منوی سه نقطه مرورگر گوشی گزینه Install app یا Add to Home screen را بزنید.");
            }
        }

        function shareContent(title, text, url) {
            if (navigator.share) {
                navigator.share({ title: title, text: text, url: url || window.location.href }).catch(() => {});
            } else {
                const payload = [title, text, url || window.location.href].filter(Boolean).join("\n");
                if (navigator.clipboard) {
                    navigator.clipboard.writeText(payload).then(() => alert("متن و لینک اشتراک‌گذاری در کلیپ‌بورد کپی شد."));
                }
            }
        }

        function shareAppOrLastReply() {
            const shareText = lastBotPlainText
                ? lastBotPlainText.slice(0, 500)
                : "سامانه هوش مصنوعی آرین";
            shareContent("هوش مصنوعی آرین", shareText, window.location.href);
        }

        function toggleTheme() {
            document.body.classList.toggle("light-theme");
            const icon = document.getElementById("theme-icon");
            icon.className = document.body.classList.contains("light-theme") ? "fa-solid fa-moon" : "fa-solid fa-sun";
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
            const input = document.getElementById("user-msg");
            input.value = text;
            input.focus();
            autoResize(input);
        }

        function selectStyle(el) {
            document.querySelectorAll("#style-pills .style-pill").forEach((p) => p.classList.remove("active"));
            el.classList.add("active");
            selectedImgStyle = el.getAttribute("data-style");
        }

        function selectRatio(el) {
            document.querySelectorAll("#ratio-pills .style-pill").forEach((p) => p.classList.remove("active"));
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
            const cleanText = String(rawOrPlain || "")
                .replace(/⚙️.*$/gm, "")
                .replace(/[*_`#>-]/g, " ")
                .replace(/\s+/g, " ")
                .trim();
            if (!cleanText) return;

            const utter = new SpeechSynthesisUtterance(cleanText);
            const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
            const faVoice = voices.find((v) => v.lang && v.lang.toLowerCase().startsWith("fa"));
            if (faVoice) {
                utter.voice = faVoice;
                utter.lang = faVoice.lang;
            } else {
                utter.lang = "fa-IR";
            }
            utter.rate = 1.0;
            utter.onstart = () => setStatus("در حال خواندن پیام...");
            utter.onend = () => setStatus("آماده دریافت پیام یا صدا");
            utter.onerror = () => setStatus("خطا در پخش صوت (صدای فارسی روی سیستم نصب نیست)");
            window.speechSynthesis.speak(utter);
        }

        function toggleVoiceInput() {
            const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
            if (!SpeechRecognition) {
                alert("این مرورگر از تشخیص گفتار پشتیبانی نمی‌کند. در Chrome یا Edge باز کنید.");
                return;
            }
            const micBtn = document.getElementById("mic-btn");
            if (isRecording && recognition) {
                try { recognition.stop(); } catch {}
                isRecording = false;
                micBtn.classList.remove("recording");
                setStatus("ضبط صدا متوقف شد");
                return;
            }

            try {
                recognition = new SpeechRecognition();
                recognition.lang = "fa-IR";
                recognition.interimResults = true;
                recognition.maxAlternatives = 1;

                const input = document.getElementById("user-msg");
                const baseText = input.value;

                recognition.onstart = () => {
                    isRecording = true;
                    micBtn.classList.add("recording");
                    setStatus("در حال گوش دادن... صحبت کنید");
                };

                recognition.onresult = (event) => {
                    let finalTranscript = "";
                    let interimTranscript = "";
                    for (let i = event.resultIndex; i < event.results.length; i++) {
                        const t = event.results[i][0].transcript;
                        if (event.results[i].isFinal) {
                            finalTranscript += t + " ";
                        } else {
                            interimTranscript += t;
                        }
                    }
                    const combined = (baseText ? baseText + " " : "") + finalTranscript + interimTranscript;
                    input.value = combined.trim();
                    autoResize(input);
                };

                recognition.onerror = (ev) => {
                    isRecording = false;
                    micBtn.classList.remove("recording");
                    const errCode = ev && ev.error ? ev.error : "unknown";
                    if (errCode === "not-allowed" || errCode === "service-not-allowed") {
                        setStatus("دسترسی میکروفون داده نشده است");
                        alert("اجازه دسترسی به میکروفون را در مرورگر فعال کنید.");
                    } else if (errCode === "no-speech") {
                        setStatus("صدایی شنیده نشد");
                    } else {
                        setStatus("خطای تشخیص صدا: " + errCode);
                    }
                };

                recognition.onend = () => {
                    isRecording = false;
                    micBtn.classList.remove("recording");
                    setStatus("آماده دریافت پیام یا صدا");
                };

                recognition.start();
            } catch {
                isRecording = false;
                micBtn.classList.remove("recording");
                setStatus("امکان شروع ضبط صدا وجود ندارد");
            }
        }

        function pinMessage(text) {
            const bar = document.getElementById("pinned-bar");
            const pText = document.getElementById("pinned-text");
            pText.innerText = "📌 پیام پین‌شده: " + text;
            bar.classList.remove("hidden");
        }

        function clearPinned() {
            document.getElementById("pinned-bar").classList.add("hidden");
        }

        function exportChatText() {
            const lines = [];
            document.querySelectorAll("#chat-box .msg-wrapper").forEach((w) => {
                const who = w.classList.contains("user") ? "کاربر" : "آرین چت";
                const msgEl = w.querySelector(".msg");
                if (msgEl) lines.push(who + ": " + msgEl.innerText.trim());
            });
            if (lines.length === 0) {
                alert("پیامی برای خروجی گرفتن وجود ندارد.");
                return;
            }
            const blob = new Blob([lines.join("\n\n")], { type: "text/plain;charset=utf-8" });
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = "arian-chat.txt";
            a.click();
            URL.revokeObjectURL(url);
        }

        function switchTab(tabName, element) {
            document.querySelectorAll(".content-area").forEach((el) => el.classList.remove("active"));
            document.querySelectorAll(".menu-item").forEach((el) => el.classList.remove("active"));
            if (tabName === "chat") {
                document.getElementById("chat-tab").classList.add("active");
                document.getElementById("current-title").innerText = "چت هوشمند و تحلیل";
            } else if (tabName === "image") {
                document.getElementById("image-tab").classList.add("active");
                document.getElementById("current-title").innerText = "استودیوی رندر تصویر";
            }
            if (element) element.classList.add("active");
        }

        function compressImageDataUrl(dataUrl, callback) {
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
                callback(canvas.toDataURL("image/jpeg", 0.82));
            };
            img.src = dataUrl;
        }

        function renderPreviews() {
            const previewBox = document.getElementById("preview-box");
            previewBox.innerHTML = "";
            if (selectedBase64Images.length === 0) {
                previewBox.classList.add("hidden");
                return;
            }
            previewBox.classList.remove("hidden");
            selectedBase64Images.forEach((imgData, idx) => {
                const thumb = document.createElement("div");
                thumb.className = "preview-thumb";
                thumb.innerHTML = `<img src="${imgData}" alt="preview"><button type="button" class="remove-btn" onclick="removeImage(${idx})">✕</button>`;
                previewBox.appendChild(thumb);
            });
        }

        function handleFileSelect(event) {
            const files = Array.from(event.target.files || []);
            files.forEach((file) => {
                if (!file.type.startsWith("image/")) return;
                const reader = new FileReader();
                reader.onload = (e) => {
                    compressImageDataUrl(e.target.result, (compressed) => {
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

        async function openCamera() {
            const modal = document.getElementById("camera-modal");
            const video = document.getElementById("camera-stream");
            modal.style.display = "flex";
            try {
                mediaStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
                video.srcObject = mediaStream;
            } catch {
                alert("دسترسی به دوربین امکان‌پذیر نیست.");
                modal.style.display = "none";
            }
        }

        function closeCamera() {
            if (mediaStream) {
                mediaStream.getTracks().forEach((track) => track.stop());
            }
            document.getElementById("camera-modal").style.display = "none";
        }

        function capturePhoto() {
            const video = document.getElementById("camera-stream");
            const canvas = document.createElement("canvas");
            canvas.width = video.videoWidth;
            canvas.height = video.videoHeight;
            canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
            compressImageDataUrl(canvas.toDataURL("image/jpeg", 0.85), (compressed) => {
                selectedBase64Images.push(compressed);
                renderPreviews();
            });
            closeCamera();
        }

        function formatBotHtml(rawText) {
            const parts = rawText.split("<small");
            const mainMarkdown = parts[0];
            const footerTag = parts[1] ? "<small" + parts[1] : "";
            const parsed = typeof marked !== "undefined" ? marked.parse(mainMarkdown) : mainMarkdown.split(String.fromCharCode(10)).join("<br>");
            return parsed + footerTag;
        }

        function appendBotMessage(chatBox, rawReply) {
            const wrapper = document.createElement("div");
            wrapper.className = "msg-wrapper bot";
            const msgDiv = document.createElement("div");
            msgDiv.className = "msg bot-msg";
            msgDiv.innerHTML = formatBotHtml(rawReply);
            lastBotPlainText = msgDiv.innerText.replace(/⚙️.*$/g, "").trim();

            const actions = document.createElement("div");
            actions.className = "msg-actions";

            const copyBtn = document.createElement("button");
            copyBtn.type = "button";
            copyBtn.innerHTML = '<i class="fa-regular fa-copy"></i> کپی';
            copyBtn.onclick = () => {
                navigator.clipboard.writeText(msgDiv.innerText);
                copyBtn.innerHTML = '<i class="fa-solid fa-check"></i> کپی شد';
            };

            const speakBtn = document.createElement("button");
            speakBtn.type = "button";
            speakBtn.innerHTML = '<i class="fa-solid fa-volume-high"></i> خواندن';
            speakBtn.onclick = () => speakText(msgDiv.innerText);

            const shareBtn = document.createElement("button");
            shareBtn.type = "button";
            shareBtn.innerHTML = '<i class="fa-solid fa-share-nodes"></i> اشتراک';
            shareBtn.onclick = () => shareContent("پاسخ هوش مصنوعی آرین", msgDiv.innerText.slice(0, 600), window.location.href);

            const pinBtn = document.createElement("button");
            pinBtn.type = "button";
            pinBtn.innerHTML = '<i class="fa-solid fa-thumbtack"></i> پین';
            pinBtn.onclick = () => pinMessage(msgDiv.innerText.trim());

            actions.appendChild(copyBtn);
            actions.appendChild(speakBtn);
            actions.appendChild(shareBtn);
            actions.appendChild(pinBtn);
            wrapper.appendChild(msgDiv);
            wrapper.appendChild(actions);
            chatBox.appendChild(wrapper);
        }

        function renderSessions(sessions) {
            const list = document.getElementById("sessions-list");
            list.innerHTML = "";
            sessions.forEach((s) => {
                const item = document.createElement("div");
                item.className = "session-item" + (s.id === currentSessionId ? " active" : "");
                item.innerHTML = `<span class="session-title" onclick="selectSession('${s.id}')">${s.title}</span><button type="button" class="session-del" title="حذف" onclick="deleteSession('${s.id}', event)">✕</button>`;
                list.appendChild(item);
            });
        }

        function loadSessions() {
            fetch("/api/sessions", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ phone: currentUserPhone })
            })
            .then((res) => res.json())
            .then((data) => {
                if (data && Array.isArray(data.sessions) && data.sessions.length > 0) {
                    const exists = data.sessions.some((s) => s.id === currentSessionId);
                    if (!exists) currentSessionId = data.sessions[0].id;
                    renderSessions(data.sessions);
                } else {
                    currentSessionId = "default";
                    renderSessions([{ id: "default", title: "گفتگوی اول" }]);
                }
                loadChatHistory();
            })
            .catch(() => {
                currentSessionId = "default";
                loadChatHistory();
            });
        }

        function createNewSession() {
            const newId = "chat-" + Date.now();
            fetch("/api/sessions/create", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ phone: currentUserPhone, session_id: newId, title: "گفتگوی جدید" })
            })
            .then(() => {
                currentSessionId = newId;
                switchTab("chat", document.getElementById("nav-chat"));
                loadSessions();
            });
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
            })
            .then(() => {
                if (currentSessionId === sid) currentSessionId = "default";
                loadSessions();
            });
        }

        function filterMessages() {
            const q = (document.getElementById("chat-search").value || "").trim().toLowerCase();
            document.querySelectorAll("#chat-box .msg-wrapper").forEach((w) => {
                if (!q) {
                    w.classList.remove("hidden");
                } else {
                    const txt = (w.innerText || "").toLowerCase();
                    w.classList.toggle("hidden", !txt.includes(q));
                }
            });
        }

        function loadChatHistory() {
            fetch("/api/get_history", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ phone: currentUserPhone, session_id: currentSessionId })
            })
            .then((res) => res.json())
            .then((data) => {
                const chatBox = document.getElementById("chat-box");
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
                } else {
                    chatBox.innerHTML = `
                        <div class="welcome-box" id="welcome-box">
                            <h2>سلام! چطور می‌توانم کمکتان کنم؟</h2>
                            <p>چند عکس بفرستید، با صدا تایپ کنید یا از پیشنهادهای زیر شروع کنید:</p>
                            <div class="quick-prompts">
                                <div class="prompt-chip" onclick="useQuickPrompt('این تصاویر را با هم مقایسه کن و نکات مهمشان را بگو.')">
                                    <i class="fa-solid fa-images"></i><span>مقایسه و تحلیل چند تصویر</span>
                                </div>
                                <div class="prompt-chip" onclick="useQuickPrompt('یک ایده خلاقانه برای کسب‌وکار یا تولید محتوا به من بده.')">
                                    <i class="fa-solid fa-lightbulb"></i><span>ایده‌پردازی خلاقانه</span>
                                </div>
                                <div class="prompt-chip" onclick="useQuickPrompt('این متن یا کد را بررسی کن و نسخه بهینه‌ترش را بنویس:')">
                                    <i class="fa-solid fa-code"></i><span>بررسی و اصلاح کد یا متن</span>
                                </div>
                                <div class="prompt-chip" onclick="useQuickPrompt('یک برنامه روزانه منظم برای مطالعه و کار به من پیشنهاد بده.')">
                                    <i class="fa-solid fa-calendar-check"></i><span>برنامه‌ریزی روزانه</span>
                                </div>
                            </div>
                        </div>`;
                }
            })
            .catch(() => {});
        }

        function clearChatHistory() {
            fetch("/api/clear_history", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ phone: currentUserPhone, session_id: currentSessionId })
            })
            .then(() => loadChatHistory())
            .catch(() => {});
        }

        function sendMessage() {
            const input = document.getElementById("user-msg");
            const chatBox = document.getElementById("chat-box");
            const text = input.value.trim();
            if (!text && selectedBase64Images.length === 0) return;

            const welcomeBox = document.getElementById("welcome-box");
            if (welcomeBox) welcomeBox.remove();

            const currentImgs = [...selectedBase64Images];
            const imgsHtml = currentImgs.length > 0
                ? `<div class="msg-images">${currentImgs.map((src) => `<img src="${src}">`).join("")}</div>`
                : "";

            const safeText = text.split(String.fromCharCode(10)).join("<br>");
            chatBox.innerHTML += `<div class="msg-wrapper user"><div class="msg user-msg">${safeText}${imgsHtml}</div></div>`;
            input.value = "";
            input.style.height = "44px";
            clearAllImages();

            const typingId = "typing-" + Date.now();
            chatBox.innerHTML += `<div id="${typingId}" class="msg-wrapper bot"><div class="msg bot-msg">در حال پردازش...</div></div>`;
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
            .then((res) => res.json())
            .then((data) => {
                const typingEl = document.getElementById(typingId);
                if (typingEl) typingEl.remove();

                if (data && data.status === "success") {
                    appendBotMessage(chatBox, data.reply);
                    const statEl = document.getElementById("stat-texts");
                    statEl.innerText = parseInt(statEl.innerText || "0", 10) + 1;
                    chatBox.scrollTop = chatBox.scrollHeight;
                    loadSessions();
                } else {
                    chatBox.innerHTML += `<div class="msg-wrapper bot"><div class="msg bot-msg" style="color: #f87171;">خطا: ${(data && data.message) || "نامشخص"}</div></div>`;
                }
            })
            .catch(() => {
                const typingEl = document.getElementById(typingId);
                if (typingEl) typingEl.remove();
                chatBox.innerHTML += `<div class="msg-wrapper bot"><div class="msg bot-msg" style="color: #f87171;">خطا در ارتباط با سرور.</div></div>`;
            });
        }

        function generateImage() {
            const prompt = document.getElementById("img-prompt").value.trim();
            const resultDiv = document.getElementById("image-result");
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
            .then((res) => res.json())
            .then((data) => {
                if (data && data.status === "success") {
                    resultDiv.innerHTML = `
                        <img src="${data.image_url}" alt="Rendered Image" />
                        <br>
                        <a href="${data.image_url}" target="_blank" download="arian-ai-image.png" class="download-img-btn">
                            <i class="fa-solid fa-download"></i> باز کردن و دانلود تصویر
                        </a>`;
                    const gallery = document.getElementById("image-gallery");
                    const thumb = document.createElement("img");
                    thumb.src = data.image_url;
                    thumb.onclick = () => {
                        resultDiv.innerHTML = `<img src="${data.image_url}" alt="Rendered Image" /><br><a href="${data.image_url}" target="_blank" download="arian-ai-image.png" class="download-img-btn"><i class="fa-solid fa-download"></i> باز کردن و دانلود تصویر</a>`;
                    };
                    gallery.prepend(thumb);

                    const statEl = document.getElementById("stat-images");
                    statEl.innerText = parseInt(statEl.innerText || "0", 10) + 1;
                } else {
                    resultDiv.innerHTML = "<p style='color: #f87171;'>خطا در تولید تصویر.</p>";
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
        conn = sqlite3.connect("database.db", check_same_thread=False)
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
        conn = sqlite3.connect("database.db", check_same_thread=False)
        cursor = conn.cursor()
        cursor.execute("SELECT id, title FROM sessions WHERE phone = ? ORDER BY created_at DESC", (phone,))
        rows = cursor.fetchall()
        conn.close()
        sessions = [{"id": r[0], "title": r[1]} for r in rows]
        return jsonify({"status": "success", "sessions": sessions})
    except Exception:
        return jsonify({"status": "success", "sessions": []})


@app.route("/api/sessions/create", methods=["POST"])
def create_session_api():
    data = request.json or {}
    phone = data.get("phone")
    sid = data.get("session_id") or f"chat-{int(datetime.datetime.now().timestamp())}"
    title = (data.get("title") or "گفتگوی جدید").strip()
    try:
        conn = sqlite3.connect("database.db", check_same_thread=False)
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
        conn = sqlite3.connect("database.db", check_same_thread=False)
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
        conn = sqlite3.connect("database.db", check_same_thread=False)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT role, content FROM chat_history WHERE phone = ? AND session_id = ? ORDER BY id ASC",
            (phone, sid),
        )
        rows = cursor.fetchall()
        conn.close()
        history = [{"role": r[0], "content": r[1]} for r in rows]
        return jsonify({"status": "success", "history": history})
    except Exception:
        return jsonify({"status": "success", "history": []})


@app.route("/api/clear_history", methods=["POST"])
def clear_history():
    data = request.json or {}
    phone = data.get("phone")
    sid = data.get("session_id") or "default"
    try:
        conn = sqlite3.connect("database.db", check_same_thread=False)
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
        conn = sqlite3.connect("database.db", check_same_thread=False)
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
            conn = sqlite3.connect("database.db", check_same_thread=False)
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET image_count = image_count + 1 WHERE phone = ?", (phone,))
            conn.commit()
            conn.close()

        return jsonify({"status": "success", "image_url": image_url})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
