from flask import Flask, render_template, request, jsonify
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

@app.route("/")
def index():
    return render_template("index.html")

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
        
        # ذخیره در دیتابیس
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
