import streamlit as st
import sqlite3
import datetime
import os
import random
import requests
import google.generativeai as genai
from PIL import Image
from io import BytesIO

# تنظیمات اصلی صفحه
st.set_page_config(page_title="آرین چت | هوش مصنوعی پیشرفته", page_icon="🤖", layout="centered")

# مدیریت چند کلید API برای افزایش چندبرابری سهمیه چت
ENV_KEYS = os.environ.get("GEMINI_API_KEY", "")
API_KEYS_LIST = [k.strip() for k in ENV_KEYS.split(",") if k.strip()]

if not API_KEYS_LIST:
    API_KEYS_LIST = [""]

def get_gemini_model():
    """تابع هوشمند برای چرخش خودکار کلیدها در صورت اتمام سهمیه (خطای 429)"""
    if "api_index" not in st.session_state:
        st.session_state.api_index = 0
        
    for _ in range(len(API_KEYS_LIST)):
        current_key = API_KEYS_LIST[st.session_state.api_index % len(API_KEYS_LIST)]
        try:
            if current_key:
                genai.configure(api_key=current_key)
            model = genai.GenerativeModel('gemini-3-flash-preview')
            return model
        except Exception:
            st.session_state.api_index += 1
            
    return genai.GenerativeModel('gemini-3-flash-preview')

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

# مقداردهی نشست‌ها (Session State)
if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "user_phone" not in st.session_state:
    st.session_state.user_phone = ""
if "user_name" not in st.session_state:
    st.session_state.user_name = ""
if "messages" not in st.session_state:
    st.session_state.messages = []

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
        history.append({"role": row[0], "content": row[1]})
    return history

def get_or_create_user(phone, name):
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

# ----------------- سیستم ورود با بازیابی دائمی چت‌ها -----------------
if not st.session_state.authenticated:
    st.title("🔐 ورود به هوش مصنوعی آرین")
    st.write("لطفاً نام و شماره تلفن خود را وارد کنید. با ورود مجدد با همین شماره، تمام چت‌های قبلی‌تان بازیابی می‌شود!")
    
    name_input = st.text_input("نام و نام خانوادگی:")
    phone_input = st.text_input("شماره تلفن همراه (مثلا 09123456789):")
    
    if st.button("ورود به سامانه و بارگذاری چت‌ها 🚀"):
        if name_input and phone_input:
            st.session_state.user_name = name_input
            st.session_state.user_phone = phone_input
            st.session_state.authenticated = True
            
            get_or_create_user(phone_input, name_input)
            log_activity(phone_input, name_input, "ورود", "کاربر وارد سامانه شد")
            
            st.session_state.messages = load_chat_from_db(phone_input)
            st.rerun()
        else:
            st.error("❌ لطفاً هم نام و هم شماره تلفن را وارد کنید.")

else:
    st.sidebar.success(f"👤 کاربر: {st.session_state.user_name}")
    st.sidebar.info(f"📞 شماره: {st.session_state.user_phone}")
    st.sidebar.caption(f"🔑 تعداد کلیدهای فعال سهمیه: {len(API_KEYS_LIST)}")
    
    if st.sidebar.button("خروج از حساب 🚪"):
        st.session_state.authenticated = False
        st.session_state.messages = []
        st.rerun()

    menu = st.sidebar.selectbox(
        "منوی اصلی سایت 👇",
        ["💬 چت هوشمند با حافظه و تصویر", "🎨 استودیوی حرفه‌ای طراحی و ساخت تصویر", "🎬 استودیوی ویدیوی واقعی", "🔑 بخش ادمین"]
    )

    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT text_count, image_count, video_count FROM users WHERE phone = ?", (st.session_state.user_phone,))
    u_data = cursor.fetchone()
    t_cnt, i_cnt, v_cnt = u_data if u_data else (0, 0, 0)
    conn.close()

    # ----------------- چت هوشمند جمنای با چرخش خودکار کلیدها -----------------
    if menu == "💬 چت هوشمند با حافظه و تصویر":
        st.title("💬 چت هوشمند و تحلیل تصویر (Google Gemini)")
        st.write(f"سلام {st.session_state.user_name} جان! سابقه مکالمات شما ذخیره می‌شود و سیستم از تمام کلیدهای سهمیه به نوبت استفاده می‌کند.")
        
        for message in st.session_state.messages:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])

        col1, col2 = st.columns([4, 1])
        with col2:
            uploaded_image = st.file_uploader("📎 آپلود عکس", type=["jpg", "png", "jpeg"], label_visibility="collapsed")
        
        with col1:
            user_prompt = st.chat_input("پیام خود را بنویسید...")

        if uploaded_image:
            st.image(uploaded_image, caption="تصویر انتخاب شده برای ارسال", width=200)

        if user_prompt or uploaded_image:
            prompt_text = user_prompt if user_prompt else "این تصویر را تحلیل کن و توضیح بده:"
            
            conn = sqlite3.connect("database.db", check_same_thread=False)
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET text_count = text_count + 1 WHERE phone = ?", (st.session_state.user_phone,))
            conn.commit()
            conn.close()
            
            log_activity(st.session_state.user_phone, st.session_state.user_name, "چت", prompt_text)
            
            display_text = prompt_text + (" [📷 همراه با عکس]" if uploaded_image else "")
            
            st.session_state.messages.append({"role": "user", "content": display_text})
            save_chat_to_db(st.session_state.user_phone, "user", display_text)
            
            with st.chat_message("user"):
                st.markdown(display_text)

            with st.chat_message("assistant"):
                success_response = False
                for attempt in range(len(API_KEYS_LIST)):
                    try:
                        model = get_gemini_model()
                        
                        gemini_history = []
                        for m in st.session_state.messages[:-1]:
                            role = "user" if m["role"] == "user" else "model"
                            clean_content = m["content"].replace(" [📷 همراه با عکس]", "")
                            gemini_history.append({"role": role, "parts": [clean_content]})

                        chat_session = model.start_chat(history=gemini_history)

                        if uploaded_image:
                            img = Image.open(uploaded_image)
                            response = chat_session.send_message([prompt_text, img])
                            full_response = response.text if response and response.text else "⚠️ پاسخ معتبری دریافت نشد."
                            st.markdown(full_response)
                        else:
                            response_stream = chat_session.send_message(prompt_text, stream=True)
                            
                            def generate_chunks():
                                for chunk in response_stream:
                                    if chunk.text:
                                        yield chunk.text

                            full_response = st.write_stream(generate_chunks())
                        
                        st.session_state.messages.append({"role": "assistant", "content": full_response})
                        save_chat_to_db(st.session_state.user_phone, "assistant", full_response)
                        success_response = True
                        break
                    
                    except Exception as e:
                        st.session_state.api_index += 1
                        if attempt == len(API_KEYS_LIST) - 1:
                            st.error(f"❌ خطا در ارتباط با هوش مصنوعی (تمامی سهمیه‌ها مصرف شده‌اند): {str(e)}")

    # ----------------- بخش استودیوی حرفه‌ای طراحی و ساخت تصویر -----------------
    elif menu == "🎨 استودیوی حرفه‌ای طراحی و ساخت تصویر":
        st.title("🎨 استودیوی تخصصی طراحی پرامپت و تصویر")
        st.write("ایده خود را وارد کنید. هوش مصنوعی ابتدا یک پرامپت کاملاً استاندارد و دقیق به انگلیسی برای موتورهای گرافیکی آماده می‌کند و تصویر شما را با جزئیات کامل می‌سازد.")
        
        image_prompt = st.text_input("توضیح تصویر (مثلا: A luxury sports car in cyber city, 8k resolution):")
        
        if st.button("تولید و رندر نهایی تصویر 🚀"):
            if image_prompt:
                with st.spinner("در حال بهینه‌سازی پرامپت و رندر تصویر... لطفا صبور باشید ⏳"):
                    # ۱. تولید پرامپت بهینه‌شده با جمنای
                    optimized_prompt = image_prompt
                    for attempt in range(len(API_KEYS_LIST)):
                        try:
                            model = get_gemini_model()
                            res = model.generate_content(
                                f"Convert this image idea into a short, highly detailed, professional English prompt for high-end rendering: {image_prompt}"
                            )
                            if res and res.text:
                                optimized_prompt = res.text.strip().replace("\n", " ")
                            break
                        except Exception:
                            st.session_state.api_index += 1

                    # ۲. تولید تصویر با استفاده از لینک مستقیم پایدار با سید تصادفی
                    try:
                        random_seed = random.randint(10000, 99999999)
                        # استفاده از اندپوینت پایدار با پرامپت کاملا دقیق
                        image_url = f"https://image.pollinations.ai/prompt/{requests.utils.quote(optimized_prompt)}?width=1024&height=1024&nologo=true&seed={random_seed}"
                        
                        response = requests.get(image_url, timeout=45)
                        if response.status_code == 200 and len(response.content) > 1000:
                            img = Image.open(BytesIO(response.content))
                            
                            st.success("✨ تصویر شما با موفقیت و بالاترین کیفیت ساخته شد!")
                            st.image(img, caption=image_prompt, use_container_width=True)
                            
                            with st.expander("مشاهده پرامپت تخصصی ساخته شده توسط هوش مصنوعی"):
                                st.write(optimized_prompt)
                                
                            log_activity(st.session_state.user_phone, st.session_state.user_name, "تولید تصویر", image_prompt)
                        else:
                            st.error("❌ دریافت تصویر به دلیل ترافیک موقت به تأخیر افتاد. لطفاً یک بار دیگر روی دکمه کلیک کنید.")
                    except Exception as e:
                        st.error(f"خطا در ارتباط با سرور رندر تصویر: {e}")
            else:
                st.warning("⚠️ لطفاً متن پرامپت را وارد کنید.")

    # ----------------- بخش‌های دیگر -----------------
    elif menu == "🎬 استودیوی ویدیوی واقعی":
        st.title("🎬 استودیوی رندر ویدیو")
        video_prompt = st.text_input("پرامپت ویدیو:")
        if st.button("ساخت و رندر ویدیوی واقعی 🎥") and video_prompt:
            st.video(f"https://image.pollinations.ai/prompt/cinematic%20video%20{video_prompt}?width=720&height=720&nologo=true")

    elif menu == "🔑 بخش ادمین":
        st.title("🔑 پنل مدیریت")
        if st.text_input("رمز عبور:", type="password") == "2345":
            conn = sqlite3.connect("database.db", check_same_thread=False)
            cursor = conn.cursor()
            cursor.execute("SELECT phone, name, text_count FROM users")
            for u in cursor.fetchall():
                st.write(f"📞 {u[0]} | 👤 {u[1]} | پیام‌ها: {u[2]}")
            conn.close()
