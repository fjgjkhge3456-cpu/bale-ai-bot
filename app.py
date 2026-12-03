from flask import Flask, render_template_string, request, jsonify
import sqlite3
import datetime
import os
import random
import urllib.parse
import google.generativeai as genai

app = Flask(__name__)

# مدیریت کلیدهای جمنای برای چت
ENV_KEYS = os.environ.get("GEMINI_API_KEY", "")
API_KEYS_LIST = [k.strip() for k in ENV_KEYS.split(",") if k.strip()]
if not API_KEYS_LIST:
    API_KEYS_LIST = [""]

api_index = 0
def get_gemini_model():
    global api_index
    for i in range(len(API_KEYS_LIST)):
        current_index = (api_index + i) % len(API_KEYS_LIST)
        current_key = API_KEYS_LIST[current_index]
        try:
            if current_key:
                genai.configure(api_key=current_key)
            model = genai.GenerativeModel('gemini-3-flash-preview')
            api_index = current_index
            return model
        except Exception:
            continue
    genai.configure(api_key=API_KEYS_LIST[0])
    return genai.GenerativeModel('gemini-3-flash-preview')

# دیتابیس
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

# قالب HTML یکپارچه داخل خود فایل پایتون (بدون نیاز به پوشه templates)
HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
    <meta charset="UTF-8">
    <title>هوش مصنوعی اختصاصی آرین</title>
    <style>
        body { font-family: Tahoma, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 0; }
        .container { max-width: 800px; margin: 50px auto; background: #1e293b; padding: 30px; border-radius: 12px; box-shadow: 0 4px 20px rgba(0,0,0,0.5); }
        input, button { width: 100%; padding: 12px; margin: 10px 0; border-radius: 8px; border: none; font-size: 16px; box-sizing: border-box; }
        input { background: #334155; color: white; }
        button { background: #3b82f6; color: white; cursor: pointer; font-weight: bold; }
        button:hover { background: #2563eb; }
        .hidden { display: none; }
        .chat-box { height: 350px; background: #0f172a; border-radius: 8px; padding: 15px; overflow-y: scroll; margin-bottom: 15px; border: 1px solid #334155; }
        .msg { margin: 10px 0; padding: 10px; border-radius: 6px; }
        .user-msg { background: #1e3a8a; text-align: right; }
        .bot-msg { background: #334155; text-align: right; }
    </style>
</head>
<body>
    <div class="container">
        <!-- فرم ورود -->
        <div id="login-section">
            <h2>🔐 ورود به سامانه اختصاصی آرین</h2>
            <input type="text" id="name" placeholder="نام و نام خانوادگی">
            <input type="text" id="phone" placeholder="شماره تلفن همراه (مثلا 09123456789)">
            <button onclick="login()">ورود به برنامه 🚀</button>
        </div>

        <!-- پنل اصلی -->
        <div id="app-section" class="hidden">
            <h2>🤖 دستیار هوشمند اختصاصی</h2>
            <div class="chat-box" id="chat-box"></div>
            <input type="text" id="user-input" placeholder="پیام خود را بنویسید...">
            <button onclick="sendMessage()">ارسال پیام 💬</button>
            <hr style="margin: 30px 0; border-color: #334155;">
            
            <h3>🎨 بخش تولید تصویر</h3>
            <input type="text" id="img-prompt" placeholder="پرامپت تصویر به فارسی یا انگلیسی...">
            <button onclick="generateImage()">ساخت تصویر 🖼️</button>
            <div id="image-result" style="text-align: center; margin-top: 15px;"></div>
        </div>
    </div>

    <script>
        let userPhone = "";
        let userName = "";

        function login() {
            userName = document.getElementById("name").value;
            userPhone = document.getElementById("phone").value;
            if(!userName || !userPhone) {
                alert("لطفا اطلاعات را کامل وارد کنید.");
                return;
            }
            fetch('/api/login', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({name: userName, phone: userPhone})
            })
            .then(res => res.json())
            .then(data => {
                if(data.status === "success") {
                    document.getElementById("login-section").classList.add("hidden");
                    document.getElementById("app-section").classList.remove("hidden");
                } else {
                    alert(data.message);
                }
            });
        }

        function sendMessage() {
            let input = document.getElementById("user-input");
            let chatBox = document.getElementById("chat-box");
            let text = input.value;
            if(!text) return;

            chatBox.innerHTML += `<div class='msg user-msg'><b>شما:</b> ${text}</div>`;
            input.value = "";
            chatBox.scrollTop = chatBox.scrollHeight;

            fetch('/api/chat', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({phone: userPhone, message: text})
            })
            .then(res => res.json())
            .then(data => {
                if(data.status === "success") {
                    chatBox.innerHTML += `<div class='msg bot-msg'><b>هوش مصنوعی:</b> ${data.reply}</div>`;
                    chatBox.scrollTop = chatBox.scrollHeight;
                }
            });
        }

        function generateImage() {
            let prompt = document.getElementById("img-prompt").value;
            let resultDiv = document.getElementById("image-result");
            if(!prompt) return;
            resultDiv.innerHTML = "در حال ساخت تصویر... لطفا صبور باشید ⏳";

            fetch('/api/image', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({prompt: prompt})
            })
            .then(res => res.json())
            .then(data => {
                if(data.status === "success") {
                    resultDiv.innerHTML = `<img src="${data.image_url}" style="max-width:100%; border-radius:8px;" />`;
                } else {
                    resultDiv.innerHTML = "خطا در تولید تصویر.";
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
        return jsonify({"status": "error", "message": "لطفا نام و شماره تلفن را وارد کنید."})
    
    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE phone = ?", (phone,))
    user = cursor.fetchone()
    if not user:
        cursor.execute("INSERT INTO users (phone, name, text_count, image_count, last_login) VALUES (?, ?, 0, 0, ?)",
                       (phone, name, str(datetime.datetime.now())))
        conn.commit()
    conn.close()
    return jsonify({"status": "success", "name": name, "phone": phone})

@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.json
    phone = data.get("phone")
    message = data.get("message")
    
    try:
        model = get_gemini_model()
        response = model.generate_content(message)
        reply = response.text if response and response.text else "پاسخی دریافت نشد."
        
        conn = sqlite3.connect("database.db", check_same_thread=False)
        cursor = conn.cursor()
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
        model = get_gemini_model()
        res = model.generate_content(f"Translate and optimize this into a detailed professional English prompt for image generation: {prompt}")
        final_p = res.text.strip().replace("\n", " ") if res and res.text else prompt
        
        encoded_p = urllib.parse.quote(final_p)
        rand_seed = random.randint(1, 999999)
        image_url = f"https://image.pollinations.ai/prompt/{encoded_p}?width=1024&height=1024&nologo=true&seed={rand_seed}"
        return jsonify({"status": "success", "image_url": image_url})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
