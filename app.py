import gradio as gr
import sqlite3
import datetime
import os
import random
import urllib.parse
import google.generativeai as genai
from PIL import Image

# مدیریت کلیدهای جمنای برای چت
ENV_KEYS = os.environ.get("GEMINI_API_KEY", "")
API_KEYS_LIST = [k.strip() for k in ENV_KEYS.split(",") if k.strip()]

if not API_KEYS_LIST:
    API_KEYS_LIST = [""]

def get_gemini_model(model_name='gemini-3-flash-preview'):
    """سیستم هوشمند چرخش بین ۵ کلید برای جلوگیری از اتمام سهمیه"""
    if "api_index" not in globals():
        global api_index
        api_index = 0
        
    for i in range(len(API_KEYS_LIST)):
        current_index = (api_index + i) % len(API_KEYS_LIST)
        current_key = API_KEYS_LIST[current_index]
        try:
            if current_key:
                genai.configure(api_key=current_key)
            model = genai.GenerativeModel(model_name)
            api_index = current_index
            return model
        except Exception:
            continue
            
    genai.configure(api_key=API_KEYS_LIST[0])
    return genai.GenerativeModel(model_name)

# راه‌اندازی دیتابیس با قابلیت ذخیره‌سازی دائمی تاریخچه چت‌ها
def init_db():
    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            phone TEXT PRIMARY KEY,
            name TEXT,
            text_count INT,
            image_count INT,
            video_count INT,
            last_login TEXT
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT,
            name TEXT,
            action_type TEXT,
            content TEXT,
            timestamp TEXT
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

def log_activity(phone, name, action_type, content):
    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO activity_logs (phone, name, action_type, content, timestamp) VALUES (?, ?, ?, ?, ?)",
        (phone, name, action_type, content, str(datetime.datetime.now()))
    )
    conn.commit()
    conn.close()

def save_chat_to_db(phone, role, content):
    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO chat_history (phone, role, content, timestamp) VALUES (?, ?, ?, ?)",
        (phone, role, content, str(datetime.datetime.now()))
    )
    conn.commit()
    conn.close()

def load_chat_from_db(phone):
    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT role, content FROM chat_history WHERE phone = ? ORDER BY id ASC", (phone,))
    rows = cursor.fetchall()
    conn.close()
    
    history = []
    for row in rows:
        history.append((row[1] if row[0] == 'user' else None, row[1] if row[0] == 'assistant' else None))
    # گرادیو تاریخچه را به صورت لیست زوجی (user, assistant) می‌خواهد
    formatted_history = []
    temp_u = None
    for row in rows:
        if row[0] == 'user':
            temp_u = row[1]
        else:
            formatted_history.append((temp_u, row[1]))
            temp_u = None
    return formatted_history

def authenticate_user(name, phone):
    if not name or not phone:
        return gr.update(visible=True), gr.update(visible=False), "❌ لطفاً نام و شماره تلفن را وارد کنید."
    
    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE phone = ?", (phone,))
    user = cursor.fetchone()
    if not user:
        cursor.execute(
            "INSERT INTO users (phone, name, text_count, image_count, video_count, last_login) VALUES (?, ?, 0, 0, 0, ?)",
            (phone, name, str(datetime.datetime.now()))
        )
        conn.commit()
    conn.close()
    
    log_activity(phone, name, "ورود", "کاربر وارد سامانه شد")
    history = load_chat_from_db(phone)
    
    return gr.update(visible=False), gr.update(visible=True), f"خوش آمدید {name} عزیز!"

# ساخت رابط کاربری با Gradio
with gr.themes.Soft() as theme:
    with gr.Blocks(theme=theme, title="آرین چت | هوش مصنوعی پیشرفته") as demo:
        current_phone = gr.State("")
        current_name = gr.State("")
        
        # صفحه ورود
        with gr.Column() as login_page:
            gr.Markdown("# 🔐 ورود به هوش مصنوعی آرین")
            gr.Markdown("نام و شماره تلفن خود را وارد کنید تا چت‌های قبلی‌تان بازیابی شود.")
            in_name = gr.Textbox(label="نام و نام خانوادگی")
            in_phone = gr.Textbox(label="شماره تلفن همراه (مثلا 09123456789)")
            login_btn = gr.Button("ورود به سامانه 🚀", variant="primary")
            login_status = gr.Markdown()

        # پنل اصلی سایت (پس از ورود)
        with gr.Column(visible=False) as main_app:
            gr.Markdown("# 🤖 سامانه جامع هوش مصنوعی آرین")
            
            with gr.Tabs():
                # تب اول: چت هوشمند
                with gr.TabItem("💬 چت هوشمند با حافظه"):
                    chatbot = gr.Chatbot(label="گفتگو با جمنای")
                    msg = gr.Textbox(label="پیام خود را بنویسید...")
                    clear = gr.Button("پاک کردن گفتگو")

                    def user_chat(user_message, history, phone, name):
                        if not user_message:
                            return history, ""
                        
                        save_chat_to_db(phone, "user", user_message)
                        log_activity(phone, name, "چت", user_message)
                        
                        try:
                            model = get_gemini_model('gemini-3-flash-preview')
                            
                            gemini_history = []
                            for h in history:
                                if h[0]: gemini_history.append({"role": "user", "parts": [h[0]]})
                                if h[1]: gemini_history.append({"role": "model", "parts": [h[1]]})
                                
                            chat_session = model.start_chat(history=gemini_history)
                            response = chat_session.send_message(user_message)
                            bot_reply = response.text if response and response.text else "⚠️ پاسخ معتبری دریافت نشد."
                        except Exception as e:
                            bot_reply = f"❌ خطا در ارتباط با هوش مصنوعی: {str(e)}"
                            
                        save_chat_to_db(phone, "assistant", bot_reply)
                        history.append((user_message, bot_reply))
                        return history, ""

                    msg.submit(user_chat, [msg, chatbot, current_phone, current_name], [chatbot, msg])

                # تب دوم: استودیوی تولید تصویر
                with gr.TabItem("🎨 استودیوی رندر تصویر"):
                    gr.Markdown("### تولید تصویر باکیفیت بالا")
                    img_prompt = gr.Textbox(label="پرامپت تصویر مورد نظر (فارسی یا انگلیسی):")
                    img_btn = gr.Button("تولید تصویر 🚀")
                    output_image = gr.Image(label="تصویر خروجی")

                    def generate_image_func(prompt):
                        if not prompt:
                            return None
                        try:
                            # بهینه‌سازی پرامپت با جمنای
                            model = get_gemini_model()
                            res = model.generate_content(f"Translate and optimize this into a detailed professional English prompt for image generation: {prompt}")
                            final_p = res.text.strip().replace("\n", " ") if res and res.text else prompt
                            
                            encoded_p = urllib.parse.quote(final_p)
                            rand_seed = random.randint(1, 999999)
                            image_url = f"https://image.pollinations.ai/prompt/{encoded_p}?width=1024&height=1024&nologo=true&seed={rand_seed}"
                            return image_url
                        except Exception as e:
                            return None

                    img_btn.click(generate_image_func, inputs=[img_prompt], outputs=[output_image])

                # تب سوم: پنل مدیریت
                with gr.TabItem("🔑 بخش ادمین"):
                    admin_pass = gr.Textbox(label="رمز عبور ادمین", type="password")
                    admin_btn = gr.Button("ورود به پنل")
                    admin_output = gr.Textbox(label="گزارش کاربران", lines=10)

                    def load_admin(pwd):
                        if pwd == "2345":
                            conn = sqlite3.connect("database.db", check_same_thread=False)
                            cursor = conn.cursor()
                            cursor.execute("SELECT phone, name, text_count FROM users")
                            rows = cursor.fetchall()
                            conn.close()
                            res = "لیست کاربران ثبت‌نام شده:\n-------------------\n"
                            for u in rows:
                                res += f"📞 شماره: {u[0]} | 👤 نام: {u[1]} | پیام‌ها: {u[2]}\n"
                            return res
                        else:
                            return "❌ رمز عبور اشتباه است!"

                    admin_btn.click(load_admin, inputs=[admin_pass], outputs=[admin_output])

        # منطق دکمه ورود
        def handle_login(name, phone):
            res_login, res_app, status_msg = authenticate_user(name, phone)
            history = load_chat_from_db(phone) if phone else []
            return res_login, res_app, status_msg, phone, name, history

        login_btn.click(
            handle_login,
            inputs=[in_name, in_phone],
            outputs=[login_page, main_app, login_status, current_phone, current_name, chatbot]
        )

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=7860)
