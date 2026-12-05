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

# مدیریت هوشمند و خطایاب ۶ کلید جمنای به صورت چرخشی
def get_api_keys():
    env_keys = os.environ.get("GEMINI_API_KEY", "")
    keys = [k.strip() for k in env_keys.replace("\n", ",").split(",") if k.strip()]
    if not keys:
        keys = [""]
    return keys

global_key_index = 0

def get_gemini_model_and_chat(gemini_history, message, image_obj=None):
    global global_key_index
    keys_list = get_api_keys()
    total_keys = len(keys_list)
    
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
            
            if image_obj:
                response = chat_session.send_message([message, image_obj])
            else:
                response = chat_session.send_message(message)
            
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

# مانیفست کاملاً استاندارد برای سازگاری کامل با PWABuilder و خروجی APK
MANIFEST_JSON = {
    "name": "هوش مصنوعی پیشرفته آرین",
    "short_name": "آرین چت",
    "start_url": "/",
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

# قالب HTML با لوگوی کوانتومی پیشرفته و رابط کاربری کامل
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
            --bg-color: #0f172a;
            --sidebar-bg: #1e293b;
            --card-bg: #1e293b;
            --accent-color: #6366f1;
            --accent-hover: #4f46e5;
            --text-main: #f8fafc;
            --text-muted: #94a3b8;
            --border-color: #334155;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; }
        body { background-color: var(--bg-color); color: var(--text-main); height: 100vh; display: flex; overflow: hidden; }
        
        #login-container {
            position: fixed; top: 0; left: 0; width: 100%; height: 100%;
            background: rgba(15, 23, 42, 0.95); display: flex; justify-content: center; align-items: center; z-index: 1000;
        }
        .login-card {
            background: var(--card-bg); padding: 40px; border-radius: 16px; width: 100%; max-width: 420px;
            box-shadow: 0 10px 25px rgba(0,0,0,0.5); border: 1px solid var(--border-color); text-align: center;
        }
        .login-card h2 { margin-bottom: 20px; color: var(--text-main); font-size: 24px; }
        .login-card input {
            width: 100%; padding: 14px; margin: 12px 0; background: #0f172a; border: 1px solid var(--border-color);
            border-radius: 8px; color: white; font-size: 15px; outline: none; transition: 0.3s;
        }
        .login-card input:focus { border-color: var(--accent-color); box-shadow: 0 0 8px rgba(99, 102, 241, 0.3); }
        .login-card button {
            width: 100%; padding: 14px; background: var(--accent-color); color: white; border: none;
            border-radius: 8px; font-size: 16px; font-weight: bold; cursor: pointer; margin-top: 15px; transition: 0.3s;
        }
        .login-card button:hover { background: var(--accent-hover); }

        aside {
            width: 280px; background: var(--sidebar-bg); border-left: 1px solid var(--border-color);
            display: flex; flex-direction: column; padding: 20px;
        }
        .brand { font-size: 18px; font-weight: bold; color: var(--text-main); margin-bottom: 25px; display: flex; align-items: center; gap: 12px; }
        
        .ai-quantum-logo {
            width: 44px; height: 44px;
            background: radial-gradient(circle, #3b82f6 0%, #1e1b4b 85%);
            border-radius: 14px; display: flex; align-items: center; justify-content: center;
            box-shadow: 0 0 25px rgba(59, 130, 246, 0.8), inset 0 0 12px rgba(244, 114, 182, 0.6);
            border: 1.5px solid #a855f7;
            position: relative; overflow: hidden;
        }
        .ai-quantum-logo::before {
            content: ''; position: absolute; width: 36px; height: 36px;
            border: 1.5px dashed rgba(56, 189, 248, 0.9); border-radius: 50%;
            animation: spin-clockwise 12s linear infinite;
        }
        .ai-quantum-logo .ring-mid {
            position: absolute; width: 28px; height: 28px;
            border: 1.5px dotted rgba(244, 114, 182, 0.9); border-radius: 50%;
            animation: spin-counter 8s linear infinite;
        }
        .ai-quantum-logo .ring-inner {
            position: absolute; width: 20px; height: 20px;
            border: 1.5px solid rgba(250, 204, 21, 0.8); border-radius: 4px;
            animation: spin-clockwise 5s linear infinite;
        }
        .ai-quantum-logo::after {
            content: ''; position: absolute; width: 8px; height: 8px;
            background: #ffffff; border-radius: 50%;
            box-shadow: 0 0 15px #ffffff, 0 0 25px #3b82f6;
            animation: pulse-glow 2s infinite ease-in-out;
        }
        @keyframes spin-clockwise {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
        }
        @keyframes spin-counter {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(-360deg); }
        }
        @keyframes pulse-glow {
            0%, 100% { transform: scale(1); opacity: 1; }
            50% { transform: scale(1.4); opacity: 0.7; }
        }

        .menu-list { list-style: none; display: flex; flex-direction: column; gap: 10px; flex-grow: 1; }
        .menu-item {
            padding: 12px 15px; border-radius: 8px; cursor: pointer; display: flex; align-items: center; gap: 12px;
            color: var(--text-muted); font-size: 15px; transition: 0.3s;
        }
        .menu-item:hover, .menu-item.active { background: var(--accent-color); color: white; }

        main { flex-grow: 1; display: flex; flex-direction: column; height: 100%; background: var(--bg-color); }
        header { padding: 20px 30px; border-bottom: 1px solid var(--border-color); display: flex; justify-content: space-between; align-items: center; }
        .user-badge { background: var(--sidebar-bg); padding: 8px 16px; border-radius: 20px; font-size: 14px; border: 1px solid var(--border-color); display: flex; align-items: center; gap: 8px; }

        .content-area { flex-grow: 1; padding: 30px; overflow-y: auto; display: none; }
        .content-area.active { display: flex; flex-direction: column; }

        .chat-box { flex-grow: 1; overflow-y: auto; padding: 20px; display: flex; flex-direction: column; gap: 15px; max-height: calc(100vh - 220px); }
        .msg { max-width: 75%; padding: 14px 18px; border-radius: 12px; line-height: 1.6; font-size: 15px; word-wrap: break-word; }
        .user-msg { background: var(--accent-color); color: white; align-self: flex-start; border-bottom-left-radius: 2px; }
        .bot-msg { background: var(--sidebar-bg); color: var(--text-main); align-self: flex-end; border-bottom-right-radius: 2px; border: 1px solid var(--border-color); }
        .msg img { max-width: 100%; border-radius: 8px; margin-top: 8px; }
        
        .chat-input-wrapper { background: var(--sidebar-bg); border-top: 1px solid var(--border-color); padding: 15px 20px; }
        .preview-container { display: flex; gap: 10px; margin-bottom: 10px; align-items: center; }
        .preview-thumb { position: relative; width: 60px; height: 60px; border-radius: 8px; overflow: hidden; border: 1px solid var(--border-color); }
        .preview-thumb img { width: 100%; height: 100%; object-fit: cover; }
        .preview-thumb .remove-btn { position: absolute; top: 2px; right: 2px; background: rgba(0,0,0,0.7); color: white; border: none; border-radius: 50%; width: 18px; height: 18px; font-size: 10px; cursor: pointer; display: flex; align-items: center; justify-content: center; }

        .chat-input-area { display: flex; gap: 10px; align-items: center; }
        .chat-input-area input[type="text"] {
            flex-grow: 1; padding: 14px; background: #0f172a; border: 1px solid var(--border-color);
            border-radius: 8px; color: white; font-size: 15px; outline: none;
        }
        .icon-btn { background: #334155; color: white; border: none; width: 45px; height: 45px; border-radius: 8px; cursor: pointer; display: flex; align-items: center; justify-content: center; font-size: 18px; transition: 0.3s; }
        .icon-btn:hover { background: var(--accent-color); }
        .send-btn { padding: 0 25px; height: 45px; background: var(--accent-color); color: white; border: none; border-radius: 8px; cursor: pointer; font-weight: bold; transition: 0.3s; display: flex; align-items: center; gap: 8px; }
        .send-btn:hover { background: var(--accent-hover); }

        #install-btn { background: linear-gradient(135deg, #10b981, #059669); }

        #camera-modal { display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.8); z-index: 2000; justify-content: center; align-items: center; flex-direction: column; }
        #camera-modal video { width: 100%; max-width: 500px; border-radius: 12px; border: 2px solid var(--border-color); }
        .camera-actions { margin-top: 15px; display: flex; gap: 15px; }

        .image-studio { text-align: center; max-width: 600px; margin: 0 auto; width: 100%; }
        .image-studio input { width: 100%; padding: 14px; background: var(--sidebar-bg); border: 1px solid var(--border-color); border-radius: 8px; color: white; margin-bottom: 15px; }
        .image-studio button { width: 100%; padding: 14px; background: var(--accent-color); color: white; border: none; border-radius: 8px; font-weight: bold; cursor: pointer; }
        #image-result { margin-top: 25px; }
        #image-result img { max-width: 100%; border-radius: 12px; box-shadow: 0 5px 15px rgba(0,0,0,0.5); border: 1px solid var(--border-color); }

        .hidden { display: none !important; }
    </style>
</head>
<body>

    <div id="login-container">
        <div class="login-card">
            <div style="display: flex; justify-content: center; margin-bottom: 15px;">
                <div class="ai-quantum-logo" style="width: 75px; height: 75px;">
                    <div class="ring-mid" style="width: 50px; height: 50px;"></div>
                    <div class="ring-inner" style="width: 32px; height: 32px;"></div>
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
            <button class="send-btn" onclick="capturePhoto()"><i class="fa-solid fa-camera"></i> ثبت عکس</button>
            <button class="send-btn" style="background: #ef4444;" onclick="closeCamera()">بستن</button>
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
            <li class="menu-item active" onclick="switchTab('chat', this)"><i class="fa-solid fa-comments"></i> چت هوشمند با حافظه</li>
            <li class="menu-item" onclick="switchTab('image', this)"><i class="fa-solid fa-image"></i> استودیوی رندر تصویر</li>
            <li class="menu-item" id="install-btn" onclick="installApp()"><i class="fa-solid fa-download"></i> نصب اپلیکیشن</li>
            <li class="menu-item" onclick="location.reload()"><i class="fa-solid fa-right-from-bracket"></i> خروج از حساب</li>
        </ul>
    </aside>

    <main id="main-app" class="hidden">
        <header>
            <div style="display: flex; align-items: center; gap: 15px;">
                <div class="ai-quantum-logo" style="width: 38px; height: 38px;">
                    <div class="ring-mid" style="width: 26px; height: 26px;"></div>
                    <div class="ring-inner" style="width: 16px; height: 16px;"></div>
                </div>
                <h3 id="current-title">چت هوشمند و تحلیل</h3>
            </div>
            <div class="user-badge"><i class="fa-solid fa-user-circle" style="color: var(--accent-color);"></i> <span id="display-name">کاربر</span></div>
        </header>

        <div id="chat-tab" class="content-area active">
            <div class="chat-box" id="chat-box">
                <div class="msg bot-msg">سلام! مانیفست کامل شد و حالا به راحتی می‌توانید از طریق PWABuilder خروجی APK بگیرید. چطور کمکتان کنم؟</div>
            </div>
            
            <div class="chat-input-wrapper">
                <div id="preview-box" class="preview-container hidden">
                    <div class="preview-thumb">
                        <img id="thumb-img" src="" alt="preview">
                        <button class="remove-btn" onclick="removeImage()">✕</button>
                    </div>
                </div>
                <div class="chat-input-area">
                    <input type="file" id="file-input" accept="image/*" class="hidden" onchange="handleFileSelect(event)">
                    <button class="icon-btn" title="آپلود تصویر" onclick="document.getElementById('file-input').click()"><i class="fa-solid fa-paperclip"></i></button>
                    <button class="icon-btn" title="دوربین" onclick="openCamera()"><i class="fa-solid fa-camera"></i></button>
                    <input type="text" id="user-msg" placeholder="پیام خود را بنویسید..." onkeypress="if(event.key === 'Enter') sendMessage()">
                    <button class="send-btn" onclick="sendMessage()"><i class="fa-solid fa-paper-plane"></i> ارسال</button>
                </div>
            </div>
        </div>

        <div id="image-tab" class="content-area">
            <div class="image-studio">
                <h2 style="margin-bottom: 15px;">🎨 استودیوی تولید تصویر پیشرفته</h2>
                <p style="color: var(--text-muted); margin-bottom: 20px;">ایده تصویر خود را بنویسید تا رندر شود.</p>
                <input type="text" id="img-prompt" placeholder="پرامپت تصویر...">
                <button onclick="generateImage()">ساخت و رندر تصویر 🖼️</button>
                <div id="image-result"></div>
            </div>
        </div>
    </main>

    <script>
        let currentUserPhone = "";
        let currentUserName = "";
        let selectedBase64Image = null;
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
            let name = document.getElementById("name-input").value;
            let phone = document.getElementById("phone-input").value;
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

        function handleFileSelect(event) {
            let file = event.target.files[0];
            if(file) {
                let reader = new FileReader();
                reader.onload = function(e) {
                    selectedBase64Image = e.target.result;
                    document.getElementById("thumb-img").src = selectedBase64Image;
                    document.getElementById("preview-box").classList.remove("hidden");
                }
                reader.readAsDataURL(file);
            }
        }

        function removeImage() {
            selectedBase64Image = null;
            document.getElementById("preview-box").classList.add("hidden");
            document.getElementById("file-input").value = "";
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
            
            selectedBase64Image = canvas.toDataURL("image/jpeg");
            document.getElementById("thumb-img").src = selectedBase64Image;
            document.getElementById("preview-box").classList.remove("hidden");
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
            if(!text && !selectedBase64Image) return;

            let currentImg = selectedBase64Image;
            let imgTagHtml = currentImg ? `<br><img src="${currentImg}">` : "";
            
            chatBox.innerHTML += `<div class='msg user-msg'>${text}${imgTagHtml}</div>`;
            input.value = "";
            removeImage();
            chatBox.scrollTop = chatBox.scrollHeight;

            fetch('/api/chat', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({phone: currentUserPhone, message: text, image: currentImg})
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
    message = data.get("message")
    img_base64 = data.get("image")
    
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
            
        pil_image = None
        if img_base64:
            header, encoded = img_base64.split(",", 1)
            image_data = base64.b64decode(encoded)
            pil_image = Image.open(io.BytesIO(image_data))
            
        if not message and pil_image:
            message = "این تصویر را تحلیل کن و توضیح بده:"
            
        reply = get_gemini_model_and_chat(gemini_history, message, pil_image)
        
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
