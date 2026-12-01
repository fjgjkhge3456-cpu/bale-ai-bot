import streamlit as st
import sqlite3
import datetime
import os
import google.generativeai as genai
from PIL import Image
from io import BytesIO

# تنظیمات اصلی صفحه
st.set_page_config(page_title="آرین چت | هوش مصنوعی پیشرفته", page_icon="🤖", layout="centered")

# مدیریت ۵ کلید API برای چرخش خودکار و عدم اتمام سهمیه چت و تصویر
ENV_KEYS = os.environ.get("GEMINI_API_KEY", "")
API_KEYS_LIST = [k.strip() for k in ENV_KEYS.split(",") if k.strip()]

if not API_KEYS_LIST:
    API_KEYS_LIST = [""]

def get_gemini_model(model_name='gemini-3-flash-preview'):
    """سیستم هوشمند چرخش بین ۵ کلید برای جلوگیری از اتمام سهمیه (خطای 429)"""
    if "api_index" not in st.session_state:
        st.session_state.api_index = 0
        
    for i in range(len(API_KEYS_LIST)):
        current_index = (st.session_state.api_index + i) % len(API_KEYS_LIST)
        current_key = API_KEYS_LIST[current_index]
        try:
            if current_key:
                genai.configure(api_key=current_key)
            model = genai.GenerativeModel(model_name)
            st.session_state.api_index = current_index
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
        ["💬 چت هوشمند با حافظه و تصویر", "🎨 استودیوی Gemini 2.5 Flash Image", "🎬 استودیوی ویدیوی واقعی", "🔑 بخش ادمین"]
    )

    conn = sqlite3.connect("database.db", check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT text_count, image_count, video_count FROM users WHERE phone = ?", (st.session_state.user_phone,))
    u_data = cursor.fetchone()
    t_cnt, i_cnt, v_cnt = u_data if u_data else (0, 0, 0)
    conn.close()

    # ----------------- چت هوشمند جمنای (کاملاً دست‌نخورده و پایدار) -----------------
    if menu == "💬 چت هوشمند با حافظه و تصویر":
        st.title("💬 چت هوشمند و تحلیل تصویر (Google Gemini)")
        st.write(f"سلام {st.session_state.user_name} جان! سیستم از ۵ کلید سهمیه به صورت چرخشی استفاده می‌کند.")
        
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
                        model = get_gemini_model('gemini-3-flash-preview')
                        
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

    # ----------------- استودیوی تصویرساز Gemini 2.5 Flash Image با چرخش خودکار ۵ کلید -----------------
    elif menu == "🎨 استودیوی Gemini 2.5 Flash Image":
        st.title("🎨 استودیوی تولید تصویر (متصل به مدل gemini-2.5-flash-image با چرخش کلیدها)")
        st.write("پرامپت خود را وارد کنید تا سیستم به صورت خودکار بین ۵ کلید سهمیه بچرخد و تصویر را رندر کند.")
        
        image_prompt = st.text_input("توضیح و پرامپت تصویر مورد نظر (فارسی یا انگلیسی):")
        
        if st.button("تولید تصویر با جمنای 🚀"):
            if image_prompt:
                with st.spinner("در حال استفاده از سیستم چرخش کلیدها و تولید تصویر با جمنای... لطفا صبور باشید ⏳"):
                    success_img = False
                    for attempt in range(len(API_KEYS_LIST)):
                        try:
                            # استفاده از سیستم چرخش کلید برای مدل تصویرساز
                            model = get_gemini_model('gemini-2.5-flash-image')
                            response = model.generate_content(image_prompt)
                            
                            generated_image = None
                            if hasattr(response, 'parts'):
                                for part in response.parts:
                                    if hasattr(part, 'inline_data') and part.inline_data:
                                        generated_image = Image.open(BytesIO(part.inline_data.data))
                                        break
                            
                            if not generated_image and hasattr(response, 'candidates'):
                                for candidate in response.candidates:
                                    if candidate.content and candidate.content.parts:
                                        for part in candidate.content.parts:
                                            if hasattr(part, 'inline_data') and part.inline_data:
                                                generated_image = Image.open(BytesIO(part.inline_data.data))
                                                break
                                    if generated_image:
                                        break

                            if generated_image:
                                st.success("✨ تصویر با موفقیت و چرخش صحیح کلیدها ساخته شد!")
                                st.image(generated_image, caption=image_prompt, use_container_width=True)
                                log_activity(st.session_state.user_phone, st.session_state.user_name, "تولید تصویر Gemini 2.5 Flash چرخش کلید", image_prompt)
                                success_img = True
                                break
                            else:
                                if response and response.text:
                                    st.info("پاسخ مدل:")
                                    st.markdown(response.text)
                                    success_img = True
                                    break
                        except Exception as e:
                            # اگر کلید فعلی ارور داد، برو سراغ کلید بعدی
                            st.session_state.api_index += 1
                            if attempt == len(API_KEYS_LIST) - 1:
                                st.error(f"❌ خطا در تمامی کلیدها: {str(e)}")
                    
                    if not success_img:
                        st.error("❌ تصویر تولید نشد. لطفاً مجدد روی دکمه کلیک کنید.")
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
