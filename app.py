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

def get_gemini_model_and_chat(gemini_history, message, image_objs=None):
    global global_key_index
    keys_list = get_api_keys()
    total_keys = len(keys_list)
    image_objs = image_objs or []
    
    for attempt in range(total_keys):
        current_index = global_key_index % total_keys
        current_key = keys_list[current_index]
        
        try:
            if current_key:
                genai.configure(api_key=current_key)
            else:
                genai.configure()
                
            model = genai.GenerativeModel('gemini-3-flash-preview')
            chat_session = model.start_chat(history=gemini_history)
            
            content_parts = [message] + image_objs
            response = chat_session.send_message(content_parts)
            
            if response and response.text:
                used_key_num = current_index + 1
                reply_text = response.text + f"\n\n<small style='color: #6366f1; opacity: 0.8;'>⚙️ [ارسال شده با کلید شماره {used_key_num} از {total_keys}]</small>"
                
                global_key_index = (global_key_index + 1) % total_keys
                return reply_text
        except Exception as e:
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
    "background_color": "#0f172a",
    "theme_color": "#6366f1",
    "description": "سامانه هوش مصنوعی پیشرفته با قابلیت حافظه، چت و رندر تصویر",
    "icons": [
        {
            "src": "https://img.icons8.com/fluency/192/google-gemini.png",
            "sizes": "192x192",
            "type": "image/png",
            "purpose": "any maskable"
        },
        {
            "src": "https://img.icons8.com/fluency/512/google-gemini.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "any maskable"
        }
    ]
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
        e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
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
    <link rel="icon" type="image/png" href="https://img.icons8.com/fluency/96/google-gemini.png">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css" rel="stylesheet">
    <style>
        :root {
            --bg-color: #0b1120;
            --sidebar-bg: #111827;
            --card-bg: #111827;
            --accent-color: #6366f1;
            --accent-hover: #4f46e5;
            --text-main: #f8fafc;
            --text-muted: #94a3b8;
            --border-color: #1e293b;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; }
        body { background-color: var(--bg-color); color: var(--text-main); height: 100vh; display: flex; overflow: hidden; }
        
        #login-container {
            position: fixed; top: 0; left: 0; width: 100%; height: 100%;
            background: rgba(11, 17, 32, 0.96); display: flex; justify-content: center; align-items: center; z-index: 1000;
        }
        .login-card {
            background: var(--card-bg); padding: 40px; border-radius: 18px; width: 100%; max-width: 420px;
            box-shadow: 0 15px 35px rgba(0,0,0,0.6); border: 1px solid var(--border-color); text-align: center;
        }
        .login-card h2 { margin-bottom: 12px; color: var(--text-main); font-size: 23px; }
        .login-card input {
            width: 100%; padding: 14px; margin: 10px 0; background: var(--bg-color); border: 1px solid var(--border-color);
            border-radius: 10px; color: white; font-size: 15px; outline: none; transition: 0.25s;
        }
        .login-card input:focus { border-color: var(--accent-color); box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.2); }
        .login-card button {
            width: 100%; padding: 14px; background: var(--accent-color); color: white; border: none;
            border-radius: 10px; font-size: 16px; font-weight: bold; cursor: pointer; margin-top: 14px; transition: 0.25s;
        }
        .login-card button:hover { background: var(--accent-hover); }

        aside {
            width: 270px; background: var(--sidebar-bg); border-left: 1px solid var(--border-color);
            display: flex; flex-direction: column; padding: 20px; flex-shrink: 0;
        }
        .brand { font-size: 17px; font-weight: bold; color: var(--text-main); margin-bottom: 24px; display: flex; align-items: center; gap: 12px; }
        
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

        .menu-list { list-style: none; display: flex; flex-direction: column; gap: 8px; flex-grow: 1; }
        .menu-item {
            padding: 12px 14px; border-radius: 10px; cursor: pointer; display: flex; align-items: center; gap: 12px;
            color: var(--text-muted); font-size: 14.5px; transition: 0.2s;
        }
        .menu-item:hover, .menu-item.active { background: var(--accent-color); color: white; }

        main { flex-grow: 1; display: flex; flex-direction: column; height: 100%; background: var(--bg-color); min-width: 0; }
        header { padding: 16px 24px; border-bottom: 1px solid var(--border-color); display: flex; justify-content: space-between; align-items: center; background: rgba(17, 24, 39, 0.7); backdrop-filter: blur(8px); }
        .user-badge { background: var(--sidebar-bg); padding: 8px 14px; border-radius: 20px; font-size: 13.5px; border: 1px solid var(--border-color); display: flex; align-items: center; gap: 8px; }

        .content-area { flex-grow: 1; display: none; overflow: hidden; }
        .content-area.active { display: flex; flex-direction: column; }

        .chat-box { flex-grow: 1; overflow-y: auto; padding: 24px; display: flex; flex-direction: column; gap: 16px; }
        .msg { max-width: 78%; padding: 14px 18px; border-radius: 14px; line-height: 1.7; font-size: 15px; word-wrap: break-word; white-space: pre-line; }
        .user-msg { background: var(--accent-color); color: white; align-self: flex-start; border-bottom-left-radius: 4px; box-shadow: 0 4px 14px rgba(99, 102, 241, 0.25); }
        .bot-msg { background: var(--sidebar-bg); color: var(--text-main); align-self: flex-end; border-bottom-right-radius: 4px; border: 1px solid var(--border-color); }
        .msg-images { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
        .msg-images img { max-width: 180px; max-height: 180px; object-fit: cover; border-radius: 10px; border: 1px solid rgba(255,255,255,0.2); }
        
        .chat-input-wrapper { background: var(--sidebar-bg); border-top: 1px solid var(--border-color); padding: 14px 20px; }
        .preview-container { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; align-items: center; }
        .preview-thumb { position: relative; width: 68px; height: 68px; border-radius: 10px; overflow: hidden; border: 1px solid var(--border-color); }
        .preview-thumb img { width: 100%; height: 100%; object-fit: cover; }
        .preview-thumb .remove-btn {
            position: absolute; top: 3px; right: 3px; background: rgba(15, 23, 42, 0.85); color: white;
            border: none; border-radius: 50%; width: 20px; height: 20px; font-size: 11px; cursor: pointer;
            display: flex; align-items: center; justify-content: center;
        }
        .preview-thumb .remove-btn:hover { background: #ef4444; }

        .chat-input-area { display: flex; gap: 10px; align-items: center; }
        .chat-input-area input[type="text"] {
            flex-grow: 1; padding: 13px 16px; background: var(--bg-color); border: 1px solid var(--border-color);
            border-radius: 10px; color: white; font-size: 15px; outline: none; transition: 0.2s;
        }
        .chat-input-area input[type="text"]:focus { border-color: var(--accent-color); }
        .icon-btn {
            background: #1e293b; color: #e2e8f0; border: 1px solid var(--border-color); width: 44px; height: 44px;
            border-radius: 10px; cursor: pointer; display: flex; align-items: center; justify-content: center; font-size: 17px; transition: 0.2s; flex-shrink: 0;
        }
        .icon-btn:hover { background: var(--accent-color); border-color: var(--accent-color); color: white; }
        .send-btn {
            padding: 0 22px; height: 44px; background: var(--accent-color); color: white; border: none;
            border-radius: 10px; cursor: pointer; font-weight: bold; transition: 0.2s; display: flex; align-items: center; gap: 8px; flex-shrink: 0;
        }
        .send-btn:hover { background: var(--accent-hover); }

        #install-btn { background: linear-gradient(135deg, #10b981, #059669); color: white; }

        #camera-modal { display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.85); z-index: 2000; justify-content: center; align-items: center; flex-direction: column; padding: 16px; }
        #camera-modal video { width: 100%; max-width: 500px; border-radius: 14px; border: 2px solid var(--border-color); }
        .camera-actions { margin-top: 16px; display: flex; gap: 12px; }

        .image-studio { text-align: center; max-width: 600px; margin: 30px auto; width: 100%; padding: 0 20px; }
        .image-studio input { width: 100%; padding: 14px; background: var(--sidebar-bg); border: 1px solid var(--border-color); border-radius: 10px; color: white; margin-bottom: 14px; outline: none; }
        .image-studio button { width: 100%; padding: 14px; background: var(--accent-color); color: white; border: none; border-radius: 10px; font-weight: bold; cursor: pointer; }
        #image-result { margin-top: 24px; }
        #image-result img { max-width: 100%; border-radius: 14px; box-shadow: 0 8px 24px rgba(0,0,0,0.5); border: 1px solid var(--border-color); }

        @media (max-width: 768px) {
            aside { width: 70px; padding: 14px 10px; align-items: center; }
            .brand span, .menu-item span { display: none; }
            .menu-item { justify-content: center; padding: 12px; }
            .msg { max-width: 90%; }
            .send-btn span { display: none; }
            .send-btn { padding: 0 14px; }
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
            <p style="color: var(--text-muted); margin-bottom: 20px; font-size: 14px;">نام و شماره تلفن خود را وارد کنید.</p>
            <input type="text" id="name-input" placeholder="نام و نام خانوادگی">
            <input type="text" id="phone-input" placeholder="شماره تلفن (مثلا 09123456789)">
            <button onclick="loginUser()">ورود به سامانه 🚀</button>
        </div>
    </div>

    <div id="camera-modal">
        <video id="camera-stream" autoplay playsinline></video>
        <div class="camera-actions">
            <button class="send-btn" onclick="capturePhoto()"><i class="fa-solid fa-camera"></i> <span>ثبت عکس</span></button>
            <button class="send-btn" style="background: #ef4444;" onclick="closeCamera()"><span>بستن</span></button>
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
            <li class="menu-item active" onclick="switchTab('chat', this)"><i class="fa-solid fa-comments"></i> <span>چت هوشمند با حافظه</span></li>
            <li class="menu-item" onclick="switchTab('image', this)"><i class="fa-solid fa-image"></i> <span>استودیوی رندر تصویر</span></li>
            <li class="menu-item" id="install-btn" onclick="installApp()"><i class="fa-solid fa-download"></i> <span>نصب اپلیکیشن</span></li>
            <li class="menu-item" onclick="location.reload()"><i class="fa-solid fa-right-from-bracket"></i> <span>خروج از حساب</span></li>
        </ul>
    </aside>

    <main id="main-app" class="hidden">
        <header>
            <div style="display: flex; align-items: center; gap: 14px;">
                <div class="ai-quantum-logo" style="width: 36px; height: 36px;">
                    <div class="ring-mid" style="width: 24px; height: 24px;"></div>
                    <div class="ring-inner" style="width: 15px; height: 15px;"></div>
                </div>
                <h3 id="current-title" style="font-size: 16px;">چت هوشمند و تحلیل</h3>
            </div>
            <div class="user-badge"><i class="fa-solid fa-user-circle" style="color: var(--accent-color);"></i> <span id="display-name">کاربر</span></div>
        </header>

        <div id="chat-tab" class="content-area active">
            <div class="chat-box" id="chat-box">
                <div class="msg bot-msg">سلام! الان می‌توانید چند تصویر را هم‌زمان انتخاب یا با دوربین بگیرید و بفرستید. چطور کمکتان کنم؟</div>
            </div>
            
            <div class="chat-input-wrapper">
                <div id="preview-box" class="preview-container hidden"></div>
                <div class="chat-input-area">
                    <input type="file" id="file-input" accept="image/*" multiple class="hidden" onchange="handleFileSelect(event)">
                    <button class="icon-btn" title="آپلود چند تصویر" onclick="document.getElementById('file-input').click()"><i class="fa-solid fa-paperclip"></i></button>
                    <button class="icon-btn" title="دوربین" onclick="openCamera()"><i class="fa-solid fa-camera"></i></button>
                    <input type="text" id="user-msg" placeholder="پیام خود را بنویسید..." onkeypress="if(event.key === 'Enter') sendMessage()">
                    <button class="send-btn" onclick="sendMessage()"><i class="fa-solid fa-paper-plane"></i> <span>ارسال</span></button>
                </div>
            </div>
        </div>

        <div id="image-tab" class="content-area">
            <div class="image-studio">
                <h2 style="margin-bottom: 12px;">🎨 استودیوی تولید تصویر پیشرفته</h2>
                <p style="color: var(--text-muted); margin-bottom: 20px; font-size: 14px;">ایده تصویر خود را بنویسید تا رندر شود.</p>
                <input type="text" id="img-prompt" placeholder="پرامپت تصویر..." onkeypress="if(event.key === 'Enter') generateImage()">
                <button onclick="generateImage()">ساخت و رندر تصویر 🖼️</button>
                <div id="image-result"></div>
            </div>
        </div>
    </main>

    <script>
        let currentUserPhone = "";
        let currentUserName = "";
        let selectedBase64Images = [];
        let mediaStream = null;
        let deferredPrompt = null;

        if ('serviceWorker' in navigator) {
            navigator.serviceWorker.register('/sw.js').then(() => {
                console.log('Service Worker Registered');
            });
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

        function loginUser() {
            let name = document.getElementById("name-input").value.trim();
            let phone = document.getElementById("phone-input").value.trim();
            if(!name || !phone) {
                alert("لطفاً نام و شماره تلفن را وارد کنید.");
                return;
            }
            
            fetch('/api/login', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({name: name, phone: phone})
            })
            .then(res => res.json())
            .then(data => {
                if(data.status === "success") {
                    currentUserPhone = phone;
                    currentUserName = name;
                    document.getElementById("display-name").innerText = name;
                    document.getElementById("login-container").classList.add("hidden");
                    document.getElementById("sidebar").classList.remove("hidden");
                    document.getElementById("main-app").classList.remove("hidden");
                    loadChatHistory();
                }
            });
        }

        function switchTab(tabName, element) {
            document.querySelectorAll('.content-area').forEach(el => el.classList.remove('active'));
            document.querySelectorAll('.menu-item').forEach(el => el.classList.remove('active'));
            
            if(tabName === 'chat') {
                document.getElementById('chat-tab').classList.add('active');
                document.getElementById('current-title').innerText = "چت هوشمند و تحلیل";
            } else if(tabName === 'image') {
                document.getElementById('image-tab').classList.add('active');
                document.getElementById('current-title').innerText = "استودیوی رندر تصویر";
            }
            element.classList.add('active');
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
                thumb.innerHTML = `<img src="${imgData}" alt="preview"><button class="remove-btn" onclick="removeImage(${idx})">✕</button>`;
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
            } catch(err) {
                alert("دسترسی به دوربین امکان‌پذیر نیست.");
                modal.style.display = "none";
            }
        }

        function closeCamera() {
            if(mediaStream) {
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

        function loadChatHistory() {
            fetch('/api/get_history', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({phone: currentUserPhone})
            })
            .then(res => res.json())
            .then(data => {
                if(data.status === "success") {
                    let chatBox = document.getElementById("chat-box");
                    chatBox.innerHTML = "";
                    data.history.forEach(item => {
                        if(item.role === 'user') {
                            chatBox.innerHTML += `<div class='msg user-msg'>${item.content}</div>`;
                        } else {
                            chatBox.innerHTML += `<div class='msg bot-msg'>${item.content}</div>`;
                        }
                    });
                    chatBox.scrollTop = chatBox.scrollHeight;
                }
            });
        }

        function sendMessage() {
            let input = document.getElementById("user-msg");
            let chatBox = document.getElementById("chat-box");
            let text = input.value.trim();
            if(!text && selectedBase64Images.length === 0) return;

            let currentImgs = [...selectedBase64Images];
            let imgsHtml = currentImgs.length > 0
                ? `<div class="msg-images">${currentImgs.map(src => `<img src="${src}">`).join("")}</div>`
                : "";
            
            chatBox.innerHTML += `<div class='msg user-msg'>${text}${imgsHtml}</div>`;
            input.value = "";
            clearAllImages();
            chatBox.scrollTop = chatBox.scrollHeight;

            fetch('/api/chat', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    phone: currentUserPhone,
                    message: text,
                    images: currentImgs
                })
            })
            .then(res => res.json())
            .then(data => {
                if(data.status === "success") {
                    chatBox.innerHTML += `<div class='msg bot-msg'>${data.reply}</div>`;
                    chatBox.scrollTop = chatBox.scrollHeight;
                } else {
                    chatBox.innerHTML += `<div class='msg bot-msg' style="color: #f87171;">خطا: ${data.message}</div>`;
                }
            });
        }

        function generateImage() {
            let prompt = document.getElementById("img-prompt").value;
            let resultDiv = document.getElementById("image-result");
            if(!prompt) return;
            resultDiv.innerHTML = "<p style='color: var(--text-muted); margin-top: 15px;'>در حال رندر تصویر... لطفا صبور باشید ⏳</p>";

            fetch('/api/image', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({prompt: prompt})
            })
            .then(res => res.json())
            .then(data => {
                if(data.status === "success") {
                    resultDiv.innerHTML = `<img src="${data.image_url}" alt="Rendered Image" />`;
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
    data = request.json
    name = data.get("name")
    phone = data.get("phone")
    if not name or not phone:
        return jsonify({"status": "error", "message": "اطلاعات ناقص است."})
    
    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE phone = ?", (phone,))
    user = cursor.fetchone()
    if not user:
        cursor.execute("INSERT INTO users (phone, name, text_count, image_count, last_login) VALUES (?, ?, 0, 0, ?)",
                       (phone, name, str(datetime.datetime.now())))
        conn.commit()
    conn.close()
    return jsonify({"status": "success", "name": name})

@app.route("/api/get_history", methods=["POST"])
def get_history():
    data = request.json
    phone = data.get("phone")
    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT role, content FROM chat_history WHERE phone = ? ORDER BY id ASC", (phone,))
    rows = cursor.fetchall()
    conn.close()
    
    history = [{"role": r[0], "content": r[1]} for r in rows]
    return jsonify({"status": "success", "history": history})

@app.route("/api/chat", methods=["POST"])
def chat_api():
    data = request.json
    phone = data.get("phone")
    message = (data.get("message") or "").strip()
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
            
        reply = get_gemini_model_and_chat(gemini_history, message, pil_images)
        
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
    data = request.json
    prompt = data.get("prompt")
    try:
        reply = get_gemini_model_and_chat([], f"Translate and optimize this into a detailed professional English prompt for image generation: {prompt}")
        clean_reply = reply.split("<small")[0] if reply else prompt
        final_p = clean_reply.strip().replace("\n", " ")
        
        encoded_p = urllib.parse.quote(final_p)
        rand_seed = random.randint(1, 999999)
        image_url = f"https://image.pollinations.ai/prompt/{encoded_p}?width=1024&height=1024&nologo=true&seed={rand_seed}"
        return jsonify({"status": "success", "image_url": image_url})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
