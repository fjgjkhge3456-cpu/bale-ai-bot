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
    "creative": "تو یک نویسنده، طراح ایده و تولیدکننده محتوای خلاق هستی. متن‌های جذاب، متفاوت و الهام‌بخش بنویس."
}

def get_gemini_model_and_chat(gemini_history, message, image_objs=None, mode="general"):
    global global_key_index
    keys_list = get_api_keys()
    total_keys = len(keys_list)
    image_objs = image_objs or []
    system_instruction = SYSTEM_MODES.get(mode, SYSTEM_MODES["general"])
    
    for attempt in range(total_keys):
        current_index = global_key_index % total_keys
        current_key = keys_list[current_index]
        
        try:
            if current_key:
                genai.configure(api_key=current_key)
            else:
                genai.configure()
                
            model = genai.GenerativeModel(
                'gemini-3-flash-preview',
                system_instruction=system_instruction
            )
            chat_session = model.start_chat(history=gemini_history)
            
            content_parts = [message] + image_objs
            response = chat_session.send_message(content_parts)
            
            if response and response.text:
                used_key_num = current_index + 1
                reply_text = response.text + f"\n\n<small style='color: #818cf8; opacity: 0.75; font-size: 11.5px;'>⚙️ کلید {used_key_num} از {total_keys}</small>"
                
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
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT,
            role TEXT,
            content TEXT,
            timestamp TEXT
        )
    """)
    conn.commit()
    conn.close()

init_db()

MANIFEST_JSON = {
    "name": "هوش مصنوعی پیشرفته آرین",
    "short_name": "آرین چت",
    "start_url": "/",
    "id": "com.arian.chat",
    "display": "standalone",
    "background_color": "#0b1120",
    "theme_color": "#6366f1",
    "description": "سامانه هوش مصنوعی پیشرفته با قابلیت حافظه، چت و رندر تصویر",
    "icons": []
}

@app.route("/manifest.json")
def manifest():
    return jsonify(MANIFEST_JSON)

@app.route("/sw.js")
def service_worker():
    sw_code = """
    self.addEventListener('install', (e) => {
        self.skipWaiting();
    });
    self.addEventListener('activate', (e) => {
        e.waitUntil(clients.claim());
    });
    self.addEventListener('fetch', (e) => {
        if (e.request.method !== 'GET') return;
        e.respondWith(
            fetch(e.request).catch(() => caches.match(e.request).then((r) => r || Response.error()))
        );
    });
    """
    return app.response_class(sw_code, mimetype='application/javascript')

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>هوش مصنوعی پیشرفته آرین</title>
    <link rel="manifest" href="/manifest.json">
    <meta name="theme-color" content="#6366f1">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css" rel="stylesheet">
    <link href="https://cdn.jsdelivr.net/gh/rastikerdar/vazirmatn@v33.003/Vazirmatn-font-face.css" rel="stylesheet">
    <script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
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
        body { background-color: var(--bg-color); color: var(--text-main); height: 100vh; display: flex; overflow: hidden; transition: background 0.25s, color 0.25s; }
        
        #login-container {
            position: fixed; top: 0; left: 0; width: 100%; height: 100%;
            background: radial-gradient(circle at top, rgba(99, 102, 241, 0.18), rgba(9, 13, 22, 0.97));
            display: flex; justify-content: center; align-items: center; z-index: 1000; padding: 16px;
        }
        .login-card {
            background: var(--card-bg); padding: 38px 32px; border-radius: 22px; width: 100%; max-width: 420px;
            box-shadow: 0 20px 45px rgba(0,0,0,0.55); border: 1px solid var(--border-color); text-align: center;
        }
        .login-card h2 { margin-bottom: 10px; color: var(--text-main); font-size: 22px; }
        .login-card input {
            width: 100%; padding: 13px 15px; margin: 9px 0; background: var(--input-bg); border: 1px solid var(--border-color);
            border-radius: 12px; color: var(--text-main); font-size: 14.5px; outline: none; transition: 0.25s;
        }
        .login-card input:focus { border-color: var(--accent-color); box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.2); }
        .login-card button {
            width: 100%; padding: 14px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none;
            border-radius: 12px; font-size: 15.5px; font-weight: bold; cursor: pointer; margin-top: 14px; transition: 0.25s;
        }
        .login-card button:hover { transform: translateY(-1px); box-shadow: 0 8px 20px rgba(99, 102, 241, 0.35); }

        aside {
            width: 275px; background: var(--sidebar-bg); border-left: 1px solid var(--border-color);
            display: flex; flex-direction: column; padding: 20px 16px; flex-shrink: 0; transition: 0.25s;
        }
        .brand { font-size: 17px; font-weight: 800; color: var(--text-main); margin-bottom: 22px; display: flex; align-items: center; gap: 12px; padding: 0 6px; }
        
        .ai-quantum-logo {
            width: 42px; height: 42px;
            background: radial-gradient(circle, #3b82f6 0%, #1e1b4b 85%);
            border-radius: 13px; display: flex; align-items: center; justify-content: center;
            box-shadow: 0 0 20px rgba(59, 130, 246, 0.65), inset 0 0 10px rgba(244, 114, 182, 0.5);
            border: 1.5px solid #a855f7;
            position: relative; overflow: hidden; flex-shrink: 0;
        }
        .ai-quantum-logo::before {
            content: ''; position: absolute; width: 34px; height: 34px;
            border: 1.5px dashed rgba(56, 189, 248, 0.9); border-radius: 50%;
            animation: spin-clockwise 12s linear infinite;
        }
        .ai-quantum-logo .ring-mid {
            position: absolute; width: 26px; height: 26px;
            border: 1.5px dotted rgba(244, 114, 182, 0.9); border-radius: 50%;
            animation: spin-counter 8s linear infinite;
        }
        .ai-quantum-logo .ring-inner {
            position: absolute; width: 18px; height: 18px;
            border: 1.5px solid rgba(250, 204, 21, 0.8); border-radius: 4px;
            animation: spin-clockwise 5s linear infinite;
        }
        .ai-quantum-logo::after {
            content: ''; position: absolute; width: 7px; height: 7px;
            background: #ffffff; border-radius: 50%;
            box-shadow: 0 0 12px #ffffff, 0 0 20px #3b82f6;
            animation: pulse-glow 2s infinite ease-in-out;
        }
        @keyframes spin-clockwise { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }
        @keyframes spin-counter { 0% { transform: rotate(0deg); } 100% { transform: rotate(-360deg); } }
        @keyframes pulse-glow { 0%, 100% { transform: scale(1); opacity: 1; } 50% { transform: scale(1.35); opacity: 0.7; } }

        .menu-list { list-style: none; display: flex; flex-direction: column; gap: 7px; flex-grow: 1; }
        .menu-item {
            padding: 12px 14px; border-radius: 12px; cursor: pointer; display: flex; align-items: center; gap: 12px;
            color: var(--text-muted); font-size: 14px; font-weight: 500; transition: 0.2s;
        }
        .menu-item:hover { background: var(--accent-soft); color: var(--text-main); }
        .menu-item.active { background: var(--accent-color); color: white; box-shadow: 0 4px 12px rgba(99, 102, 241, 0.3); }
        .menu-divider { height: 1px; background: var(--border-color); margin: 8px 0; }

        .stats-card {
            background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 14px;
            padding: 12px; margin-bottom: 10px; font-size: 12.5px; color: var(--text-muted);
        }
        .stats-row { display: flex; justify-content: space-between; margin-top: 6px; color: var(--text-main); font-weight: 600; }

        main { flex-grow: 1; display: flex; flex-direction: column; height: 100%; background: var(--bg-color); min-width: 0; }
        header {
            padding: 14px 22px; border-bottom: 1px solid var(--border-color); display: flex;
            justify-content: space-between; align-items: center; gap: 12px; background: var(--sidebar-bg);
        }
        .header-controls { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
        .mode-select {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color);
            padding: 8px 12px; border-radius: 10px; font-size: 13px; outline: none; cursor: pointer;
        }
        .header-icon-btn {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color);
            width: 38px; height: 38px; border-radius: 10px; cursor: pointer; display: flex; align-items: center; justify-content: center; transition: 0.2s;
        }
        .header-icon-btn:hover { border-color: var(--accent-color); color: var(--accent-color); }
        .user-badge { background: var(--input-bg); padding: 7px 14px; border-radius: 20px; font-size: 13px; border: 1px solid var(--border-color); display: flex; align-items: center; gap: 8px; }

        .content-area { flex-grow: 1; display: none; overflow: hidden; }
        .content-area.active { display: flex; flex-direction: column; }

        .chat-box { flex-grow: 1; overflow-y: auto; padding: 22px; display: flex; flex-direction: column; gap: 16px; scroll-behavior: smooth; }
        .welcome-box { max-width: 680px; margin: auto; text-align: center; padding: 24px; }
        .welcome-box h2 { font-size: 22px; margin-bottom: 8px; }
        .welcome-box p { color: var(--text-muted); font-size: 14px; margin-bottom: 22px; }
        .quick-prompts { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; text-align: right; }
        .prompt-chip {
            background: var(--sidebar-bg); border: 1px solid var(--border-color); padding: 13px 15px;
            border-radius: 14px; cursor: pointer; font-size: 13.5px; color: var(--text-main); transition: 0.2s;
            display: flex; align-items: center; gap: 10px;
        }
        .prompt-chip:hover { border-color: var(--accent-color); transform: translateY(-2px); background: var(--accent-soft); }
        .prompt-chip i { color: var(--accent-color); font-size: 16px; }

        .msg-wrapper { display: flex; flex-direction: column; max-width: 80%; }
        .msg-wrapper.user { align-self: flex-start; }
        .msg-wrapper.bot { align-self: flex-end; }
        .msg { padding: 14px 18px; border-radius: 16px; line-height: 1.75; font-size: 14.5px; word-wrap: break-word; }
        .user-msg { background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border-bottom-left-radius: 4px; box-shadow: 0 4px 15px rgba(99, 102, 241, 0.25); }
        .bot-msg { background: var(--bot-bubble); color: var(--text-main); border-bottom-right-radius: 4px; border: 1px solid var(--border-color); }
        
        .bot-msg p { margin-bottom: 8px; }
        .bot-msg p:last-child { margin-bottom: 0; }
        .bot-msg ul, .bot-msg ol { padding-right: 20px; margin: 8px 0; }
        .bot-msg pre {
            background: #070b14; color: #e2e8f0; padding: 12px 14px; border-radius: 10px;
            overflow-x: auto; direction: ltr; text-align: left; margin: 10px 0; font-size: 13px; border: 1px solid #1e293b;
        }
        .bot-msg code { font-family: Consolas, monospace; background: rgba(99, 102, 241, 0.15); padding: 2px 6px; border-radius: 5px; font-size: 13px; }
        .bot-msg pre code { background: transparent; padding: 0; }

        .msg-actions { display: flex; gap: 6px; margin-top: 5px; opacity: 0.75; }
        .msg-actions button {
            background: transparent; border: none; color: var(--text-muted); font-size: 12px; cursor: pointer;
            padding: 3px 7px; border-radius: 6px; display: flex; align-items: center; gap: 4px; transition: 0.2s;
        }
        .msg-actions button:hover { background: var(--accent-soft); color: var(--accent-color); }

        .msg-images { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
        .msg-images img { max-width: 175px; max-height: 175px; object-fit: cover; border-radius: 10px; border: 1px solid rgba(255,255,255,0.2); }

        .typing-dots { display: inline-flex; gap: 5px; padding: 6px 4px; }
        .typing-dots span {
            width: 8px; height: 8px; background: var(--accent-color); border-radius: 50%;
            animation: bounce 1.3s infinite ease-in-out;
        }
        .typing-dots span:nth-child(2) { animation-delay: 0.15s; }
        .typing-dots span:nth-child(3) { animation-delay: 0.3s; }
        @keyframes bounce { 0%, 80%, 100% { transform: scale(0.6); opacity: 0.4; } 40% { transform: scale(1); opacity: 1; } }
        
        .chat-input-wrapper { background: var(--sidebar-bg); border-top: 1px solid var(--border-color); padding: 14px 20px; }
        .preview-container { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; align-items: center; }
        .preview-thumb { position: relative; width: 66px; height: 66px; border-radius: 10px; overflow: hidden; border: 1px solid var(--border-color); }
        .preview-thumb img { width: 100%; height: 100%; object-fit: cover; }
        .preview-thumb .remove-btn {
            position: absolute; top: 3px; right: 3px; background: rgba(15, 23, 42, 0.85); color: white;
            border: none; border-radius: 50%; width: 20px; height: 20px; font-size: 11px; cursor: pointer;
            display: flex; align-items: center; justify-content: center;
        }
        .preview-thumb .remove-btn:hover { background: #ef4444; }

        .chat-input-area { display: flex; gap: 9px; align-items: flex-end; }
        .chat-input-area textarea {
            flex-grow: 1; padding: 12px 15px; background: var(--input-bg); border: 1px solid var(--border-color);
            border-radius: 12px; color: var(--text-main); font-size: 14.5px; outline: none; resize: none;
            min-height: 46px; max-height: 130px; line-height: 1.5; transition: 0.2s;
        }
        .chat-input-area textarea:focus { border-color: var(--accent-color); }
        .icon-btn {
            background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); width: 46px; height: 46px;
            border-radius: 12px; cursor: pointer; display: flex; align-items: center; justify-content: center; font-size: 17px; transition: 0.2s; flex-shrink: 0;
        }
        .icon-btn:hover, .icon-btn.recording { background: var(--accent-color); border-color: var(--accent-color); color: white; }
        .icon-btn.recording { background: #ef4444; border-color: #ef4444; animation: pulse-glow 1s infinite; }
        .send-btn {
            padding: 0 22px; height: 46px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none;
            border-radius: 12px; cursor: pointer; font-weight: bold; transition: 0.2s; display: flex; align-items: center; gap: 8px; flex-shrink: 0;
        }
        .send-btn:hover { opacity: 0.92; transform: translateY(-1px); }

        #install-btn { background: linear-gradient(135deg, #10b981, #059669); color: white; }

        #camera-modal { display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.85); z-index: 2000; justify-content: center; align-items: center; flex-direction: column; padding: 16px; }
        #camera-modal video { width: 100%; max-width: 500px; border-radius: 16px; border: 2px solid var(--border-color); }
        .camera-actions { margin-top: 16px; display: flex; gap: 12px; }

        .image-studio { text-align: center; max-width: 680px; margin: 24px auto; width: 100%; padding: 0 20px; overflow-y: auto; }
        .studio-card { background: var(--sidebar-bg); border: 1px solid var(--border-color); border-radius: 18px; padding: 24px; }
        .studio-card input { width: 100%; padding: 14px; background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; color: var(--text-main); margin-bottom: 14px; outline: none; }
        .style-pills { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-bottom: 16px; }
        .style-pill {
            background: var(--input-bg); border: 1px solid var(--border-color); color: var(--text-muted);
            padding: 7px 14px; border-radius: 20px; font-size: 13px; cursor: pointer; transition: 0.2s;
        }
        .style-pill.active, .style-pill:hover { background: var(--accent-color); color: white; border-color: var(--accent-color); }
        .studio-btn { width: 100%; padding: 14px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none; border-radius: 12px; font-weight: bold; font-size: 15px; cursor: pointer; }
        #image-result { margin-top: 22px; }
        #image-result img { max-width: 100%; border-radius: 16px; box-shadow: 0 10px 30px rgba(0,0,0,0.45); border: 1px solid var(--border-color); }
        .download-img-btn {
            display: inline-flex; align-items: center; gap: 8px; margin-top: 12px; padding: 10px 20px;
            background: #10b981; color: white; text-decoration: none; border-radius: 10px; font-size: 14px; font-weight: bold;
        }

        @media (max-width: 768px) {
            aside { width: 68px; padding: 14px 8px; align-items: center; }
            .brand span, .menu-item span, .stats-card { display: none; }
            .menu-item { justify-content: center; padding: 12px; }
            .msg-wrapper { max-width: 92%; }
            .send-btn span { display: none; }
            .send-btn { padding: 0 14px; }
            .user-badge span { display: none; }
        }

        .hidden { display: none !important; }
    </style>
</head>
<body>

    <div id="login-container">
        <div class="login-card">
            <div style="display: flex; justify-content: center; margin-bottom: 16px;">
                <div class="ai-quantum-logo" style="width: 72px; height: 72px;">
                    <div class="ring-mid" style="width: 48px; height: 48px;"></div>
                    <div class="ring-inner" style="width: 30px; height: 30px;"></div>
                </div>
            </div>
            <h2>ورود به هوش مصنوعی آرین</h2>
            <p style="color: var(--text-muted); margin-bottom: 20px; font-size: 13.5px;">نسخه حرفه‌ای با حافظه، تحلیل چندتصویری و استودیوی تصویر</p>
            <input type="text" id="name-input" placeholder="نام و نام خانوادگی">
            <input type="text" id="phone-input" placeholder="شماره تلفن (مثلا 09123456789)">
            <button type="button" onclick="loginUser()">ورود به سامانه 🚀</button>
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
            <div class="ai-quantum-logo">
                <div class="ring-mid"></div>
                <div class="ring-inner"></div>
            </div>
            <span>هوش مصنوعی آرین</span>
        </div>
        <ul class="menu-list">
            <li class="menu-item active" onclick="switchTab('chat', this)"><i class="fa-solid fa-comments"></i> <span>چت هوشمند</span></li>
            <li class="menu-item" onclick="switchTab('image', this)"><i class="fa-solid fa-wand-magic-sparkles"></i> <span>استودیوی تصویر</span></li>
            <div class="menu-divider"></div>
            <li class="menu-item" onclick="clearChatHistory()"><i class="fa-solid fa-trash-can"></i> <span>پاک کردن تاریخچه چت</span></li>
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
            <div style="display: flex; align-items: center; gap: 12px;">
                <h3 id="current-title" style="font-size: 16px;">چت هوشمند و تحلیل</h3>
            </div>
            <div class="header-controls">
                <select id="ai-mode" class="mode-select" title="حالت پاسخ‌گویی هوش مصنوعی">
                    <option value="general">🧠 دستیار همه‌کاره</option>
                    <option value="coder">💻 برنامه‌نویس حرفه‌ای</option>
                    <option value="teacher">📚 معلم و توضیح ساده</option>
                    <option value="creative">✨ ایده‌پرداز و نویسنده</option>
                </select>
                <button type="button" class="header-icon-btn" onclick="toggleTheme()" title="تغییر تم روشن/تیره">
                    <i id="theme-icon" class="fa-solid fa-sun"></i>
                </button>
                <div class="user-badge"><i class="fa-solid fa-user-circle" style="color: var(--accent-color);"></i> <span id="display-name">کاربر</span></div>
            </div>
        </header>

        <div id="chat-tab" class="content-area active">
            <div class="chat-box" id="chat-box">
                <div class="welcome-box" id="welcome-box">
                    <h2>سلام! چطور می‌توانم کمکتان کنم؟</h2>
                    <p>می‌توانید چند عکس بفرستید، با صدا تایپ کنید یا از پیشنهادهای زیر شروع کنید:</p>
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
                <div id="preview-box" class="preview-container hidden"></div>
                <div class="chat-input-area">
                    <input type="file" id="file-input" accept="image/*" multiple class="hidden" onchange="handleFileSelect(event)">
                    <button type="button" class="icon-btn" title="آپلود چند تصویر" onclick="document.getElementById('file-input').click()"><i class="fa-solid fa-paperclip"></i></button>
                    <button type="button" class="icon-btn" title="دوربین" onclick="openCamera()"><i class="fa-solid fa-camera"></i></button>
                    <button type="button" class="icon-btn" id="mic-btn" title="تایپ صوتی فارسی" onclick="toggleVoiceInput()"><i class="fa-solid fa-microphone"></i></button>
                    <textarea id="user-msg" rows="1" placeholder="پیام خود را بنویسید... (Enter برای ارسال، Shift+Enter خط جدید)" oninput="autoResize(this)" onkeydown="handleKeyDown(event)"></textarea>
                    <button type="button" class="send-btn" onclick="sendMessage()"><i class="fa-solid fa-paper-plane"></i> <span>ارسال</span></button>
                </div>
            </div>
        </div>

        <div id="image-tab" class="content-area">
            <div class="image-studio">
                <div class="studio-card">
                    <h2 style="margin-bottom: 8px; font-size: 20px;">🎨 استودیوی تولید تصویر پیشرفته</h2>
                    <p style="color: var(--text-muted); margin-bottom: 18px; font-size: 13.5px;">ایده خود را به فارسی بنویسید و سبک دلخواه را انتخاب کنید:</p>
                    <input type="text" id="img-prompt" placeholder="مثلاً: یک فضانورد ایرانی روی مریخ در غروب آفتاب..." onkeypress="if(event.key === 'Enter') generateImage()">
                    <div class="style-pills" id="style-pills">
                        <div class="style-pill active" data-style="photorealistic, ultra detailed, 8k, cinematic lighting" onclick="selectStyle(this)">واقع‌گرایانه</div>
                        <div class="style-pill" data-style="anime style, vibrant colors, studio ghibli inspired, detailed" onclick="selectStyle(this)">انیمه</div>
                        <div class="style-pill" data-style="3d render, unreal engine 5, octane render, smooth lighting" onclick="selectStyle(this)">سه‌بعدی (3D)</div>
                        <div class="style-pill" data-style="cyberpunk, neon lights, futuristic city, sci-fi" onclick="selectStyle(this)">سایبرپانک</div>
                        <div class="style-pill" data-style="digital oil painting, artistic brushstrokes, masterpiece" onclick="selectStyle(this)">نقاشی دیجیتال</div>
                    </div>
                    <button type="button" class="studio-btn" onclick="generateImage()">ساخت و رندر تصویر 🖼️</button>
                    <div id="image-result"></div>
                </div>
            </div>
        </div>
    </main>

    <script>
        let currentUserPhone = "";
        let currentUserName = "";
        let selectedBase64Images = [];
        let mediaStream = null;
        let deferredPrompt = null;
        let selectedImgStyle = "photorealistic, ultra detailed, 8k, cinematic lighting";
        let recognition = null;
        let isRecording = false;

        if ('serviceWorker' in navigator) {
            navigator.serviceWorker.register('/sw.js').catch(() => {});
        }

        window.addEventListener('beforeinstallprompt', (e) => {
            e.preventDefault();
            deferredPrompt = e;
            document.getElementById('install-btn').style.display = 'flex';
        });

        function installApp() {
            if (deferredPrompt) {
                deferredPrompt.prompt();
                deferredPrompt.userChoice.then((choiceResult) => {
                    if (choiceResult.outcome === 'accepted') {
                        document.getElementById('install-btn').style.display = 'none';
                    }
                    deferredPrompt = null;
                });
            } else {
                alert("برای نصب روی موبایل: از منوی سه نقطه مرورگر گوشی (کروم) گزینه 'Install app' یا 'Add to Home screen' را انتخاب کنید.");
            }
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
            document.querySelectorAll(".style-pill").forEach(p => p.classList.remove("active"));
            el.classList.add("active");
            selectedImgStyle = el.getAttribute("data-style");
        }

        function toggleVoiceInput() {
            const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
            if (!SpeechRecognition) {
                alert("مرورگر شما از تایپ صوتی پشتیبانی نمی‌کند.");
                return;
            }
            const micBtn = document.getElementById("mic-btn");
            if (isRecording && recognition) {
                recognition.stop();
                return;
            }
            recognition = new SpeechRecognition();
            recognition.lang = "fa-IR";
            recognition.interimResults = false;
            recognition.onstart = () => {
                isRecording = true;
                micBtn.classList.add("recording");
            };
            recognition.onresult = (event) => {
                const transcript = event.results[0][0].transcript;
                const input = document.getElementById("user-msg");
                input.value = (input.value ? input.value + " " : "") + transcript;
                autoResize(input);
            };
            recognition.onend = () => {
                isRecording = false;
                micBtn.classList.remove("recording");
            };
            recognition.start();
        }

        function loginUser() {
            const name = document.getElementById("name-input").value.trim();
            const phone = document.getElementById("phone-input").value.trim();
            if (!name || !phone) {
                alert("لطفاً نام و شماره تلفن را وارد کنید.");
                return;
            }

            fetch('/api/login', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({name: name, phone: phone})
            })
            .then(async (res) => {
                const text = await res.text();
                try {
                    return JSON.parse(text);
                } catch {
                    throw new Error("پاسخ نامعتبر از سرور: " + text.slice(0, 120));
                }
            })
            .then((data) => {
                if (data.status === "success") {
                    currentUserPhone = phone;
                    currentUserName = name;
                    document.getElementById("display-name").innerText = name;
                    document.getElementById("stat-texts").innerText = data.text_count || 0;
                    document.getElementById("stat-images").innerText = data.image_count || 0;
                    document.getElementById("login-container").classList.add("hidden");
                    document.getElementById("sidebar").classList.remove("hidden");
                    document.getElementById("main-app").classList.remove("hidden");
                    loadChatHistory();
                } else {
                    alert(data.message || "خطا در ورود به سامانه");
                }
            })
            .catch((err) => {
                console.error("Login error:", err);
                alert("خطا در ورود: " + err.message);
            });
        }

        function switchTab(tabName, element) {
            document.querySelectorAll('.content-area').forEach(el => el.classList.remove('active'));
            document.querySelectorAll('.menu-item').forEach(el => el.classList.remove('active'));
            
            if (tabName === 'chat') {
                document.getElementById('chat-tab').classList.add('active');
                document.getElementById('current-title').innerText = "چت هوشمند و تحلیل";
            } else if (tabName === 'image') {
                document.getElementById('image-tab').classList.add('active');
                document.getElementById('current-title').innerText = "استودیوی رندر تصویر";
            }
            if (element) element.classList.add('active');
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
            files.forEach(file => {
                if (!file.type.startsWith("image/")) return;
                const reader = new FileReader();
                reader.onload = function(e) {
                    selectedBase64Images.push(e.target.result);
                    renderPreviews();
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
            } catch (err) {
                alert("دسترسی به دوربین امکان‌پذیر نیست.");
                modal.style.display = "none";
            }
        }

        function closeCamera() {
            if (mediaStream) {
                mediaStream.getTracks().forEach(track => track.stop());
            }
            document.getElementById("camera-modal").style.display = "none";
        }

        function capturePhoto() {
            const video = document.getElementById("camera-stream");
            let canvas = document.createElement("canvas");
            canvas.width = video.videoWidth;
            canvas.height = video.videoHeight;
            let ctx = canvas.getContext("2d");
            ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
            
            selectedBase64Images.push(canvas.toDataURL("image/jpeg"));
            renderPreviews();
            closeCamera();
        }

        function formatBotHtml(rawText) {
            const parts = rawText.split("<small");
            const mainMarkdown = parts[0];
            const footerTag = parts[1] ? "<small" + parts[1] : "";
            const parsed = typeof marked !== "undefined" ? marked.parse(mainMarkdown) : mainMarkdown.split("\n").join("<br>");
            return parsed + footerTag;
        }

        function appendBotMessage(chatBox, rawReply) {
            const wrapper = document.createElement("div");
            wrapper.className = "msg-wrapper bot";
            const msgDiv = document.createElement("div");
            msgDiv.className = "msg bot-msg";
            msgDiv.innerHTML = formatBotHtml(rawReply);

            const actions = document.createElement("div");
            actions.className = "msg-actions";
            const copyBtn = document.createElement("button");
            copyBtn.type = "button";
            copyBtn.innerHTML = '<i class="fa-regular fa-copy"></i> کپی متن';
            copyBtn.onclick = () => {
                navigator.clipboard.writeText(msgDiv.innerText);
                copyBtn.innerHTML = '<i class="fa-solid fa-check"></i> کپی شد';
                setTimeout(() => copyBtn.innerHTML = '<i class="fa-regular fa-copy"></i> کپی متن', 1500);
            };
            actions.appendChild(copyBtn);

            wrapper.appendChild(msgDiv);
            wrapper.appendChild(actions);
            chatBox.appendChild(wrapper);
        }

        function loadChatHistory() {
            fetch('/api/get_history', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({phone: currentUserPhone})
            })
            .then(res => res.json())
            .then(data => {
                if (data.status === "success" && data.history.length > 0) {
                    let chatBox = document.getElementById("chat-box");
                    chatBox.innerHTML = "";
                    data.history.forEach(item => {
                        if (item.role === 'user') {
                            chatBox.innerHTML += `<div class="msg-wrapper user"><div class="msg user-msg">${item.content}</div></div>`;
                        } else {
                            appendBotMessage(chatBox, item.content);
                        }
                    });
                    chatBox.scrollTop = chatBox.scrollHeight;
                }
            });
        }

        function clearChatHistory() {
            if (!confirm("تاریخچه چت پاک شود؟")) return;
            fetch('/api/clear_history', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({phone: currentUserPhone})
            })
            .then(res => res.json())
            .then(data => {
                if (data.status === "success") {
                    document.getElementById("chat-box").innerHTML = `<div class="msg-wrapper bot"><div class="msg bot-msg">تاریخچه پاک شد. گفتگوی جدید را شروع کنید!</div></div>`;
                }
            });
        }

        function sendMessage() {
            let input = document.getElementById("user-msg");
            let chatBox = document.getElementById("chat-box");
            let text = input.value.trim();
            if (!text && selectedBase64Images.length === 0) return;

            const welcomeBox = document.getElementById("welcome-box");
            if (welcomeBox) welcomeBox.remove();

            let currentImgs = [...selectedBase64Images];
            let imgsHtml = currentImgs.length > 0
                ? `<div class="msg-images">${currentImgs.map(src => `<img src="${src}">`).join("")}</div>`
                : "";
            
            const safeText = text.split("\n").join("<br>");
            chatBox.innerHTML += `<div class="msg-wrapper user"><div class="msg user-msg">${safeText}${imgsHtml}</div></div>`;
            input.value = "";
            input.style.height = "46px";
            clearAllImages();

            const typingId = "typing-" + Date.now();
            chatBox.innerHTML += `<div id="${typingId}" class="msg-wrapper bot"><div class="msg bot-msg"><div class="typing-dots"><span></span><span></span><span></span></div></div></div>`;
            chatBox.scrollTop = chatBox.scrollHeight;

            const selectedMode = document.getElementById("ai-mode").value;

            fetch('/api/chat', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    phone: currentUserPhone,
                    message: text,
                    images: currentImgs,
                    mode: selectedMode
                })
            })
            .then(res => res.json())
            .then(data => {
                const typingEl = document.getElementById(typingId);
                if (typingEl) typingEl.remove();

                if (data.status === "success") {
                    appendBotMessage(chatBox, data.reply);
                    const statEl = document.getElementById("stat-texts");
                    statEl.innerText = parseInt(statEl.innerText || "0") + 1;
                    chatBox.scrollTop = chatBox.scrollHeight;
                } else {
                    chatBox.innerHTML += `<div class="msg-wrapper bot"><div class="msg bot-msg" style="color: #f87171;">خطا: ${data.message}</div></div>`;
                }
            })
            .catch(() => {
                const typingEl = document.getElementById(typingId);
                if (typingEl) typingEl.remove();
                chatBox.innerHTML += `<div class="msg-wrapper bot"><div class="msg bot-msg" style="color: #f87171;">خطا در ارتباط با سرور.</div></div>`;
            });
        }

        function generateImage() {
            let prompt = document.getElementById("img-prompt").value.trim();
            let resultDiv = document.getElementById("image-result");
            if (!prompt) return;
            resultDiv.innerHTML = "<p style='color: var(--text-muted); margin-top: 15px;'>در حال رندر تصویر... لطفا صبور باشید ⏳</p>";

            fetch('/api/image', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({prompt: prompt, style: selectedImgStyle, phone: currentUserPhone})
            })
            .then(res => res.json())
            .then(data => {
                if (data.status === "success") {
                    resultDiv.innerHTML = `
                        <img src="${data.image_url}" alt="Rendered Image" />
                        <br>
                        <a href="${data.image_url}" target="_blank" download="arian-ai-image.png" class="download-img-btn">
                            <i class="fa-solid fa-download"></i> باز کردن و دانلود تصویر
                        </a>`;
                    const statEl = document.getElementById("stat-images");
                    statEl.innerText = parseInt(statEl.innerText || "0") + 1;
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
    
    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT text_count, image_count FROM users WHERE phone = ?", (phone,))
    user = cursor.fetchone()
    if not user:
        cursor.execute("INSERT INTO users (phone, name, text_count, image_count, last_login) VALUES (?, ?, 0, 0, ?)",
                       (phone, name, str(datetime.datetime.now())))
        conn.commit()
        text_count, image_count = 0, 0
    else:
        text_count, image_count = user[0] or 0, user[1] or 0
    conn.close()
    return jsonify({"status": "success", "name": name, "text_count": text_count, "image_count": image_count})

@app.route("/api/get_history", methods=["POST"])
def get_history():
    data = request.json or {}
    phone = data.get("phone")
    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT role, content FROM chat_history WHERE phone = ? ORDER BY id ASC", (phone,))
    rows = cursor.fetchall()
    conn.close()
    
    history = [{"role": r[0], "content": r[1]} for r in rows]
    return jsonify({"status": "success", "history": history})

@app.route("/api/clear_history", methods=["POST"])
def clear_history():
    data = request.json or {}
    phone = data.get("phone")
    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM chat_history WHERE phone = ?", (phone,))
    conn.commit()
    conn.close()
    return jsonify({"status": "success"})

@app.route("/api/chat", methods=["POST"])
def chat_api():
    data = request.json or {}
    phone = data.get("phone")
    message = (data.get("message") or "").strip()
    mode = data.get("mode", "general")
    imgs_base64 = data.get("images") or []
    if not imgs_base64 and data.get("image"):
        imgs_base64 = [data.get("image")]
    
    try:
        conn = sqlite3.connect("database.db", check_same_thread=False)
        cursor = conn.cursor()
        cursor.execute("SELECT role, content FROM chat_history WHERE phone = ? ORDER BY id ASC", (phone,))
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
        
        cursor.execute("INSERT INTO chat_history (phone, role, content, timestamp) VALUES (?, 'user', ?, ?)", (phone, message, str(datetime.datetime.now())))
        cursor.execute("INSERT INTO chat_history (phone, role, content, timestamp) VALUES (?, 'assistant', ?, ?)", (phone, reply, str(datetime.datetime.now())))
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
    phone = data.get("phone")
    try:
        reply = get_gemini_model_and_chat([], f"Translate and optimize this into a concise, vivid English image generation prompt (without extra commentary): {prompt}")
        clean_reply = reply.split("<small")[0] if reply else prompt
        final_p = f"{clean_reply.strip().replace(chr(10), ' ')}, {style}"
        
        encoded_p = urllib.parse.quote(final_p)
        rand_seed = random.randint(1, 999999)
        image_url = f"https://image.pollinations.ai/prompt/{encoded_p}?width=1024&height=1024&nologo=true&seed={rand_seed}"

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
