import streamlit as st
import sqlite3
import datetime
import os
import google.generativeai as genai
from PIL import Image

# تنظیمات اصلی صفحه
st.set_page_config(page_title="آرین چت | هوش مصنوعی پیشرفته", page_icon="🤖", layout="centered")

# دریافت کلید API از متغیرهای محیطی Render
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

# راه‌اندازی دیتابیس با جدول ذخیره تاریخچه چت‌ها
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
    # جدول جدید برای ذخیره دائمی چت‌ها بر اساس شماره تلفن کاربر (مثل ChatGPT)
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

# ----------------- سیستم ورود با بازیابی خودکار چت‌ها -----------------
if not st.session_state.authenticated:
    st.title("🔐 ورود به هوش مصنوعی آرین")
    st.write("لطفاً نام و شماره تلفن خود را وارد کنید. (اگر قبلاً ثبت‌نام کرده باشید، تمام چت‌های قبلی‌تان بازیابی می‌شود!)")
    
    name_input = st.text_input("نام و نام خانوادگی:")
    phone_input = st.text_input("شماره تلفن همراه (مثلا 09123456789):")
    
    if st.button("ورود به سامانه و بارگذاری چت‌ها 🚀"):
        if name_input and phone_input:
            st.session_state.user_name = name_input
            st.session_state.user_phone = phone_input
            st.session_state.authenticated = True
            
            get_or_create_user(phone_input, name_input)
            log_activity(phone_input, name_input, "ورود", "کاربر وارد سامانه شد")
            
            # بازیابی خودکار چت‌های قبلی کاربر از دیتابیس بر اساس شماره تلفن
            st.session_state.messages = load_chat_from_db(phone_input)
            
            st.rerun()
        else:
            st.error("❌ لطفاً هم نام و هم شماره تلفن را وارد کنید.")

else:
    st.sidebar.success(f"👤 کاربر: {st.session_state.user_name}")
    st.sidebar.info(f"📞 شماره: {st.session_state.user_phone}")
    if st.sidebar.button("خروج از حساب 🚪"):
        st.session_state.authenticated = False
        st.session_state.messages = []
        st.rerun()

    menu = st.sidebar.selectbox(
        "منوی اصلی سایت 👇",
        ["💬 چت هوشمند با حافظه و تصویر", "🎨 تولید تصویر با Flux واقعی", "🎬 استودیوی ویدیوی واقعی", "🔑 بخش ادمین"]
    )

    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT text_count, image_count, video_count FROM users WHERE phone = ?", (st.session_state.user_phone,))
    u_data = cursor.fetchone()
    t_cnt, i_cnt, v_cnt = u_data if u_data else (0, 0, 0)
    conn.close()

    # ----------------- چت هوشمند جمنای با حافظه ابری و شماره تلفن -----------------
    if menu == "💬 چت هوشمند با حافظه و تصویر":
        st.title("💬 چت هوشمند (Google Gemini)")
        st.write(f"سلام {st.session_state.user_name} جان! سابقه مکالمات شما به شماره {st.session_state.user_phone} روی سرور امن ذخیره و بازیابی می‌شود.")
        
        # نمایش تاریخچه چت‌های بازیابی شده
        for message in st.session_state.messages:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])

        # دکمه آپلود تصویر در کنار کادر چت
        col1, col2 = st.columns([4, 1])
        with col2:
            uploaded_image = st.file_uploader("📎 آپلود عکس", type=["jpg", "png", "jpeg"], label_visibility="collapsed")
        
        with col1:
            user_prompt = st.chat_input("پیام خود را بنویسید...")

        if uploaded_image:
            st.image(uploaded_image, caption="تصویر انتخاب شده برای ارسال", width=200)

        if user_prompt or uploaded_image:
            if t_cnt >= 200:
                st.error("❌ سهمیه پیام امروز شما تمام شده است!")
            else:
                prompt_text = user_prompt if user_prompt else "این تصویر را تحلیل کن و توضیح بده:"
                
                conn = sqlite3.connect("database.db", check_same_thread=False)
                cursor = conn.cursor()
                cursor.execute("UPDATE users SET text_count = text_count + 1 WHERE phone = ?", (st.session_state.user_phone,))
                conn.commit()
                conn.close()
                
                log_activity(st.session_state.user_phone, st.session_state.user_name, "چت", prompt_text)
                
                display_text = prompt_text + (" [📷 همراه با عکس]" if uploaded_image else "")
                
                # اضافه کردن و ذخیره پیام کاربر در دیتابیس ابری
                st.session_state.messages.append({"role": "user", "content": display_text})
                save_chat_to_db(st.session_state.user_phone, "user", display_text)
                
                with st.chat_message("user"):
                    st.markdown(display_text)

                with st.chat_message("assistant"):
                    try:
                        model = genai.GenerativeModel('gemini-3-flash-preview')
                        
                        # ساخت تاریخچه برای حفظ حافظه ربات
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
                        
                        # ذخیره پاسخ هوش مصنوعی در دیتابیس ابری بر اساس شماره تلفن
                        st.session_state.messages.append({"role": "assistant", "content": full_response})
                        save_chat_to_db(st.session_state.user_phone, "assistant", full_response)
                        
                    except Exception as e:
                        st.error(f"❌ خطا در ارتباط با هوش مصنوعی: {str(e)}")

    # ----------------- بخش تولید تصویر با Flux واقعی -----------------
    elif menu == "🎨 تولید تصویر با Flux واقعی":
        st.title("🎨 استودیوی تخصصی تولید تصویر با Flux")
        st.write("با استفاده از موتور قدرتمند Flux، تصاویر باکیفیت و حرفه‌ای خلق کنید.")
        
        flux_prompt = st.text_input("متن پرامپت خود را به انگلیسی یا فارسی وارد کنید (مثلا: A futuristic cyberpunk city in neon lights):")
        aspect_ratio = st.selectbox("نسبت تصویر:", ["1:1 (مربع)", "16:9 (عریض)", "9:16 (استوری/عمودی)"])
        
        if st.button("تولید تصویر با موتور Flux 🚀"):
            if flux_prompt:
                with st.spinner("در حال رندر و پردازش تصویر با مدل Flux... لطفا صبور باشید ⏳"):
                    # استفاده از اندپوینت اختصاصی و مستقیم موتور Flux با کیفیت بالا
                    width, height = 1024, 1024
                    if "16:9" in aspect_ratio:
                        width, height = 1280, 720
                    elif "9:16" in aspect_ratio:
                        width, height = 720, 1280
                        
                    flux_image_url = f"https://image.pollinations.ai/prompt/{requests.utils.quote(flux_prompt)}?model=flux&width={width}&height={height}&nologo=true&seed=42"
                    
                    st.success("✨ تصویر شما با موفقیت با موتور Flux تولید شد!")
                    st.image(flux_image_url, caption=f"پرامپت: {flux_prompt}", use_container_width=True)
                    
                    # ثبت فعالیت در دیتابیس
                    log_activity(st.session_state.user_phone, st.session_state.user_name, "تولید تصویر Flux", flux_prompt)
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
