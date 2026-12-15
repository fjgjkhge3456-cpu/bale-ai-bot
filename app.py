from flask import Flask, render_template_string, request, jsonify, redirect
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
    "concise": "پاسخ‌ها را بسیار کوتاه، مستقیم، بدون حاشیه و در قالب نکات کلیدی یا مراحل سریع بنویس.",
}


def get_gemini_model_and_chat(gemini_history, message, image_objs=None, mode="general", temperature=0.7):
    global global_key_index
    keys_list = get_api_keys()
    total_keys = len(keys_list)
    image_objs = image_objs or []
    system_instruction = SYSTEM_MODES.get(mode, SYSTEM_MODES["general"])
    temp_val = float(temperature) if temperature is not None else 0.7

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
                generation_config={"temperature": temp_val},
            )
            chat_session = model.start_chat(history=gemini_history)

            content_parts = [message] + image_objs
            response = chat_session.send_message(content_parts)

            if response and response.text:
                used_key_num = current_index + 1
                reply_text = (
                    response.text
                    + f"\n\n<small style='color: #818cf8; opacity: 0.75; font-size: 11.5px;'>کلید {used_key_num} از {total_keys}</small>"
                )
                global_key_index = (global_key_index + 1) % total_keys
                return reply_text
        except Exception:
            global_key_index = (global_key_index + 1) % total_keys
            continue

    return None


def get_db():
    conn = sqlite3.connect("database.db", timeout=10, check_same_thread=False)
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
    conn.commit()
    return conn


LOGIN_PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ورود به سامانه آرین</title>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; font-family: Tahoma, sans-serif; }
body { background: #090d16; color: #f8fafc; min-height: 100vh; display: flex; justify-content: center; align-items: center; padding: 16px; }
.box { background: #151e32; border: 1px solid #1f2937; border-radius: 20px; padding: 32px 24px; width: 100%; max-width: 390px; text-align: center; }
h1 { font-size: 20px; margin-bottom: 8px; }
p { color: #94a3b8; font-size: 13px; margin-bottom: 18px; }
input { width: 100%; padding: 12px 14px; margin-bottom: 10px; background: #0d1322; border: 1px solid #1f2937; border-radius: 12px; color: #f8fafc; font-size: 14px; }
button { width: 100%; padding: 13px; margin-top: 6px; background: #6366f1; color: #fff; border: none; border-radius: 12px; font-size: 15px; font-weight: bold; cursor: pointer; }
</style>
</head>
<body>
<div class="box">
<h1>ورود به هوش مصنوعی آرین</h1>
<p>نام و شماره خود را وارد کنید</p>
<form action="/do-login" method="POST">
<input type="text" name="name" placeholder="نام و نام خانوادگی">
<input type="text" name="phone" placeholder="شماره تلفن (مثلا 09123456789)">
<button type="submit">ورود به سامانه</button>
</form>
</div>
</body>
</html>"""


APP_PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>هوش مصنوعی پیشرفته آرین</title>
<style>
:root {
  --bg-color: #090d16;
  --sidebar-bg: #111827;
  --card-bg: #151e32;
  --input-bg: #0d1322;
  --accent-color: #6366f1;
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
  --accent-soft: rgba(79, 70, 229, 0.1);
  --text-main: #0f172a;
  --text-muted: #64748b;
  --border-color: #e2e8f0;
  --bot-bubble: #ffffff;
}
* { box-sizing: border-box; margin: 0; padding: 0; font-family: Tahoma, 'Segoe UI', sans-serif; }
body { background-color: var(--bg-color); color: var(--text-main); height: 100vh; display: flex; overflow: hidden; }
aside { width: 280px; background: var(--sidebar-bg); border-left: 1px solid var(--border-color); display: flex; flex-direction: column; padding: 15px 13px; flex-shrink: 0; overflow-y: auto; }
.brand { font-size: 15.5px; font-weight: bold; margin-bottom: 12px; display: flex; align-items: center; gap: 10px; }
.ai-quantum-logo { width: 36px; height: 36px; background: radial-gradient(circle, #3b82f6 0%, #1e1b4b 85%); border-radius: 12px; border: 1.5px solid #a855f7; position: relative; flex-shrink: 0; }
.ai-quantum-logo::after { content: ''; position: absolute; width: 8px; height: 8px; background: #ffffff; border-radius: 50%; top: 50%; left: 50%; transform: translate(-50%, -50%); }
.new-chat-btn { width: 100%; padding: 10px 14px; background: var(--accent-color); color: white; border: none; border-radius: 12px; font-size: 13px; font-weight: bold; cursor: pointer; margin-bottom: 10px; }
.sessions-list { display: flex; flex-direction: column; gap: 5px; max-height: 130px; overflow-y: auto; margin-bottom: 10px; }
.session-item { padding: 8px 10px; border-radius: 10px; background: var(--input-bg); color: var(--text-muted); font-size: 12px; cursor: pointer; display: flex; justify-content: space-between; gap: 6px; }
.session-item.active { border: 1px solid var(--accent-color); color: var(--text-main); background: var(--accent-soft); }
.session-del { background: transparent; border: none; color: var(--text-muted); cursor: pointer; font-size: 11px; }
.menu-list { list-style: none; display: flex; flex-direction: column; gap: 5px; flex-grow: 1; }
.menu-item { padding: 10px 12px; border-radius: 12px; cursor: pointer; display: flex; align-items: center; gap: 10px; color: var(--text-muted); font-size: 13px; }
.menu-item:hover { background: var(--accent-soft); color: var(--text-main); }
.menu-item.active { background: var(--accent-color); color: white; }
.menu-divider { height: 1px; background: var(--border-color); margin: 5px 0; }
.option-box { background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; padding: 10px; margin-bottom: 8px; font-size: 12px; color: var(--text-muted); }
.option-box label { display: flex; justify-content: space-between; margin-bottom: 5px; color: var(--text-main); }
.option-box input[type="range"] { width: 100%; accent-color: var(--accent-color); }
.stats-card { background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 14px; padding: 10px; margin-bottom: 8px; font-size: 12px; color: var(--text-muted); }
.stats-row { display: flex; justify-content: space-between; margin-top: 4px; color: var(--text-main); font-weight: bold; }
main { flex-grow: 1; display: flex; flex-direction: column; height: 100%; background: var(--bg-color); min-width: 0; }
header { padding: 11px 16px; border-bottom: 1px solid var(--border-color); display: flex; justify-content: space-between; align-items: center; gap: 10px; background: var(--sidebar-bg); }
.header-controls { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.search-input { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); padding: 7px 10px; border-radius: 10px; font-size: 12px; outline: none; width: 130px; }
.mode-select { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); padding: 7px 9px; border-radius: 10px; font-size: 12px; outline: none; }
.header-icon-btn { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); height: 34px; padding: 0 10px; border-radius: 10px; cursor: pointer; font-size: 12px; }
.user-badge { background: var(--input-bg); padding: 6px 11px; border-radius: 20px; font-size: 12px; border: 1px solid var(--border-color); }
.pinned-bar { background: var(--accent-soft); border-bottom: 1px solid var(--border-color); padding: 8px 16px; font-size: 12.5px; display: flex; align-items: center; justify-content: space-between; }
.content-area { flex-grow: 1; display: none; overflow: hidden; }
.content-area.active { display: flex; flex-direction: column; }
.chat-box { flex-grow: 1; overflow-y: auto; padding: 18px; display: flex; flex-direction: column; gap: 14px; }
.welcome-box { max-width: 720px; margin: auto; text-align: center; padding: 18px; }
.welcome-box h2 { font-size: 20px; margin-bottom: 8px; }
.welcome-box p { color: var(--text-muted); font-size: 13.5px; margin-bottom: 16px; }
.quick-prompts { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 9px; text-align: right; }
.prompt-chip { background: var(--sidebar-bg); border: 1px solid var(--border-color); padding: 11px 13px; border-radius: 13px; cursor: pointer; font-size: 12.5px; }
.msg-wrapper { display: flex; flex-direction: column; max-width: 82%; }
.msg-wrapper.user { align-self: flex-start; }
.msg-wrapper.bot { align-self: flex-end; }
.msg { padding: 12px 15px; border-radius: 16px; line-height: 1.75; font-size: 14px; word-wrap: break-word; }
.user-msg { background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; }
.bot-msg { background: var(--bot-bubble); color: var(--text-main); border: 1px solid var(--border-color); }
.msg-actions { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
.msg-actions button { background: transparent; border: none; color: var(--text-muted); font-size: 11.5px; cursor: pointer; padding: 3px 7px; }
.msg-images { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.msg-images img { max-width: 175px; max-height: 175px; object-fit: cover; border-radius: 10px; }
.status-hint { font-size: 12px; color: var(--text-muted); margin-bottom: 8px; display: flex; justify-content: space-between; }
.mini-link-btn { background: none; border: none; color: var(--text-muted); cursor: pointer; font-size: 11.5px; margin-right: 8px; }
.chat-input-wrapper { background: var(--sidebar-bg); border-top: 1px solid var(--border-color); padding: 11px 16px; }
.preview-container { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; }
.preview-thumb { position: relative; width: 64px; height: 64px; border-radius: 10px; overflow: hidden; border: 1px solid var(--border-color); }
.preview-thumb img { width: 100%; height: 100%; object-fit: cover; }
.preview-thumb .remove-btn { position: absolute; top: 3px; right: 3px; background: rgba(15, 23, 42, 0.85); color: white; border: none; border-radius: 50%; width: 20px; height: 20px; font-size: 11px; cursor: pointer; }
.chat-input-area { display: flex; gap: 7px; align-items: flex-end; }
.chat-input-area textarea { flex-grow: 1; padding: 11px 13px; background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; color: var(--text-main); font-size: 14px; outline: none; resize: none; min-height: 43px; max-height: 130px; line-height: 1.5; }
.icon-btn { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); width: 43px; height: 43px; border-radius: 12px; cursor: pointer; font-size: 14px; flex-shrink: 0; }
.icon-btn.recording { background: #ef4444; color: white; }
.send-btn { padding: 0 17px; height: 43px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none; border-radius: 12px; cursor: pointer; font-weight: bold; flex-shrink: 0; }
#camera-modal { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.85); z-index: 2000; justify-content: center; align-items: center; flex-direction: column; padding: 16px; }
#camera-modal video { width: 100%; max-width: 500px; border-radius: 16px; }
.camera-actions { margin-top: 16px; display: flex; gap: 12px; }
.image-studio { text-align: center; max-width: 760px; margin: 16px auto; width: 100%; padding: 0 16px; overflow-y: auto; }
.studio-card { background: var(--sidebar-bg); border: 1px solid var(--border-color); border-radius: 18px; padding: 20px; }
.studio-card input { width: 100%; padding: 12px; background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; color: var(--text-main); margin-bottom: 11px; outline: none; }
.style-pills { display: flex; flex-wrap: wrap; gap: 7px; justify-content: center; margin-bottom: 11px; }
.style-pill { background: var(--input-bg); border: 1px solid var(--border-color); color: var(--text-muted); padding: 6px 12px; border-radius: 20px; font-size: 12px; cursor: pointer; }
.style-pill.active { background: var(--accent-color); color: white; }
.studio-btn { width: 100%; padding: 12px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none; border-radius: 12px; font-weight: bold; font-size: 14.5px; cursor: pointer; }
#image-result { margin-top: 18px; }
#image-result img { max-width: 100%; border-radius: 16px; }
.download-img-btn { display: inline-block; margin-top: 10px; padding: 8px 16px; background: #10b981; color: white; text-decoration: none; border-radius: 10px; font-size: 13px; font-weight: bold; }
.gallery-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(115px, 1fr)); gap: 9px; margin-top: 16px; }
.gallery-grid img { width: 100%; height: 115px; object-fit: cover; border-radius: 10px; cursor: pointer; }
@media (max-width: 768px) {
  aside { width: 60px; padding: 12px 7px; align-items: center; }
  .brand span, .menu-item span, .stats-card, .option-box, .sessions-list, .new-chat-btn span { display: none; }
  .user-badge, .search-input, .share-label { display: none; }
}
.hidden { display: none !important; }
</style>
<script>
window.arianState = {
  userName: "کاربر",
  userPhone: "09000000000",
  sessionId: "default",
  imgsList: [],
  camStream: null,
  imgStyle: "photorealistic, ultra detailed, 8k, cinematic lighting",
  imgW: 1024,
  imgH: 1024,
  rec: null,
  recording: false,
  lastReplyPlain: ""
};

window.openTab = function(name) {
  var chatTab = document.getElementById("chat-tab");
  var imgTab = document.getElementById("image-tab");
  var navChat = document.getElementById("nav-chat");
  var navImg = document.getElementById("nav-image");
  var title = document.getElementById("current-title");
  if (chatTab) chatTab.classList.remove("active");
  if (imgTab) imgTab.classList.remove("active");
  if (navChat) navChat.classList.remove("active");
  if (navImg) navImg.classList.remove("active");
  if (name === "chat") {
    if (chatTab) chatTab.classList.add("active");
    if (navChat) navChat.classList.add("active");
    if (title) title.textContent = "چت هوشمند و تحلیل";
  } else {
    if (imgTab) imgTab.classList.add("active");
    if (navImg) navImg.classList.add("active");
    if (title) title.textContent = "استودیوی رندر تصویر";
  }
};

window.growBox = function(el) {
  if (!el) return;
  el.style.height = "auto";
  el.style.height = Math.min(el.scrollHeight, 130) + "px";
};

window.clearDraft = function() {
  var ta = document.getElementById("user-msg");
  if (!ta) return;
  ta.value = "";
  window.growBox(ta);
};

window.usePrompt = function(txt) {
  var ta = document.getElementById("user-msg");
  if (!ta) return;
  ta.value = txt;
  window.growBox(ta);
  ta.focus();
};

window.onMsgKey = function(e) {
  if (e && e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    window.sendChat();
  }
};

window.toggleTheme = function() {
  document.body.classList.toggle("light-theme");
  var ic = document.getElementById("theme-icon");
  if (ic) ic.textContent = document.body.classList.contains("light-theme") ? "🌙" : "☀️";
};

window.searchChat = function(q) {
  var s = String(q || "").trim().toLowerCase();
  var items = document.querySelectorAll("#chat-box .msg-wrapper");
  for (var i = 0; i < items.length; i++) {
    var ok = !s || String(items[i].innerText || "").toLowerCase().indexOf(s) !== -1;
    items[i].classList.toggle("hidden", !ok);
  }
};

window.shareReply = function() {
  var txt = window.arianState.lastReplyPlain || window.location.href;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(txt).catch(function() {});
  }
  alert("کپی شد.");
};

window.stopSpeech = function() {
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  var st = document.getElementById("voice-status");
  if (st) st.textContent = "خواندن صوتی متوقف شد";
};

window.pickStyle = function(el, styleVal) {
  var pills = document.querySelectorAll("#style-pills .style-pill");
  for (var i = 0; i < pills.length; i++) pills[i].classList.remove("active");
  if (el) el.classList.add("active");
  window.arianState.imgStyle = styleVal;
};

window.pickRatio = function(el, w, h) {
  var pills = document.querySelectorAll("#ratio-pills .style-pill");
  for (var i = 0; i < pills.length; i++) pills[i].classList.remove("active");
  if (el) el.classList.add("active");
  window.arianState.imgW = w;
  window.arianState.imgH = h;
};

window.renderThumbs = function() {
  var box = document.getElementById("preview-box");
  var list = window.arianState.imgsList;
  if (!box) return;
  box.innerHTML = "";
  if (!list.length) {
    box.classList.add("hidden");
    return;
  }
  box.classList.remove("hidden");
  for (var i = 0; i < list.length; i++) {
    (function(idx) {
      var d = document.createElement("div");
      d.className = "preview-thumb";
      var im = document.createElement("img");
      im.src = list[idx];
      var b = document.createElement("button");
      b.type = "button";
      b.className = "remove-btn";
      b.textContent = "✕";
      b.onclick = function() {
        window.arianState.imgsList.splice(idx, 1);
        window.renderThumbs();
      };
      d.appendChild(im);
      d.appendChild(b);
      box.appendChild(d);
    })(i);
  }
};

window.compressImg = function(dataUrl, cb) {
  var im = new Image();
  im.onload = function() {
    var maxS = 1280, w = im.width, h = im.height;
    if (w > maxS || h > maxS) {
      if (w > h) { h = Math.round((h * maxS) / w); w = maxS; }
      else { w = Math.round((w * maxS) / h); h = maxS; }
    }
    var cv = document.createElement("canvas");
    cv.width = w; cv.height = h;
    cv.getContext("2d").drawImage(im, 0, 0, w, h);
    cb(cv.toDataURL("image/jpeg", 0.82));
  };
  im.src = dataUrl;
};

window.onFilesSelected = function(inp) {
  var files = (inp && inp.files) ? inp.files : [];
  for (var i = 0; i < files.length; i++) {
    (function(f) {
      if (!f.type || f.type.indexOf("image/") !== 0) return;
      var rd = new FileReader();
      rd.onload = function(ev) {
        window.compressImg(ev.target.result, function(c) {
          window.arianState.imgsList.push(c);
          window.renderThumbs();
        });
      };
      rd.readAsDataURL(f);
    })(files[i]);
  }
  if (inp) inp.value = "";
};

window.openCam = function() {
  var modal = document.getElementById("camera-modal");
  if (!modal) return;
  modal.style.display = "flex";
  navigator.mediaDevices.getUserMedia({ video: true, audio: false }).then(function(st) {
    window.arianState.camStream = st;
    var vid = document.getElementById("camera-stream");
    if (vid) vid.srcObject = st;
  }).catch(function() { modal.style.display = "none"; });
};

window.camClose = function() {
  var st = window.arianState.camStream;
  if (st) st.getTracks().forEach(function(t) { t.stop(); });
  var modal = document.getElementById("camera-modal");
  if (modal) modal.style.display = "none";
};

window.camCapture = function() {
  var v = document.getElementById("camera-stream");
  if (!v) return;
  var cv = document.createElement("canvas");
  cv.width = v.videoWidth || 640;
  cv.height = v.videoHeight || 480;
  cv.getContext("2d").drawImage(v, 0, 0, cv.width, cv.height);
  window.compressImg(cv.toDataURL("image/jpeg", 0.85), function(c) {
    window.arianState.imgsList.push(c);
    window.renderThumbs();
  });
  window.camClose();
};

window.toggleMic = function() {
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var micBtn = document.getElementById("mic-btn");
  if (!SR) return;
  if (window.arianState.recording && window.arianState.rec) {
    try { window.arianState.rec.stop(); } catch (e) {}
    window.arianState.recording = false;
    if (micBtn) micBtn.classList.remove("recording");
    return;
  }
  var r = new SR();
  r.lang = "fa-IR";
  r.interimResults = true;
  var base = (document.getElementById("user-msg") || {}).value || "";
  r.onstart = function() {
    window.arianState.recording = true;
    if (micBtn) micBtn.classList.add("recording");
    var st = document.getElementById("voice-status");
    if (st) st.textContent = "در حال گوش دادن...";
  };
  r.onresult = function(ev) {
    var ft = "", it = "";
    for (var i = ev.resultIndex; i < ev.results.length; i++) {
      var t = ev.results[i][0].transcript;
      if (ev.results[i].isFinal) ft += t + " ";
      else it += t;
    }
    var ta = document.getElementById("user-msg");
    if (ta) {
      ta.value = ((base ? base + " " : "") + ft + it).trim();
      window.growBox(ta);
    }
  };
  r.onend = function() {
    window.arianState.recording = false;
    if (micBtn) micBtn.classList.remove("recording");
    var st = document.getElementById("voice-status");
    if (st) st.textContent = "آماده دریافت پیام یا صدا";
  };
  window.arianState.rec = r;
  r.start();
};

window.addBotMsg = function(box, txt) {
  if (!box) return;
  var w = document.createElement("div");
  w.className = "msg-wrapper bot";
  var m = document.createElement("div");
  m.className = "msg bot-msg";
  m.innerHTML = String(txt || "").split("\n").join("<br>");
  window.arianState.lastReplyPlain = String(m.innerText || "").split("کلید ")[0].trim();

  var act = document.createElement("div");
  act.className = "msg-actions";
  var cp = document.createElement("button");
  cp.type = "button"; cp.textContent = "کپی";
  cp.onclick = function() {
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(m.innerText).catch(function() {});
    cp.textContent = "کپی شد";
  };
  var sp = document.createElement("button");
  sp.type = "button"; sp.textContent = "خواندن";
  sp.onclick = function() {
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
      var u = new SpeechSynthesisUtterance(String(m.innerText || "").split("کلید ")[0]);
      u.lang = "fa-IR";
      window.speechSynthesis.speak(u);
    }
  };
  var pn = document.createElement("button");
  pn.type = "button"; pn.textContent = "پین";
  pn.onclick = function() {
    var pt = document.getElementById("pinned-text");
    var pb = document.getElementById("pinned-bar");
    if (pt) pt.textContent = "پیام پین‌شده: " + String(m.innerText || "").trim();
    if (pb) pb.classList.remove("hidden");
  };
  act.appendChild(cp); act.appendChild(sp); act.appendChild(pn);
  w.appendChild(m); w.appendChild(act);
  box.appendChild(w);
};

window.renderSessionList = function(arr) {
  var list = document.getElementById("sessions-list");
  if (!list) return;
  list.innerHTML = "";
  for (var i = 0; i < arr.length; i++) {
    (function(s) {
      var row = document.createElement("div");
      row.className = "session-item" + (s.id === window.arianState.sessionId ? " active" : "");
      var sp = document.createElement("span");
      sp.className = "session-title";
      sp.textContent = s.title;
      sp.onclick = function() {
        window.arianState.sessionId = s.id;
        window.openTab("chat");
        window.syncSessions();
      };
      var dl = document.createElement("button");
      dl.type = "button"; dl.className = "session-del"; dl.textContent = "✕";
      dl.onclick = function(ev) {
        ev.stopPropagation();
        fetch("/api/sessions/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ phone: window.arianState.userPhone, session_id: s.id })
        }).then(function() {
          if (window.arianState.sessionId === s.id) window.arianState.sessionId = "default";
          window.syncSessions();
        }).catch(function() {});
      };
      row.appendChild(sp); row.appendChild(dl);
      list.appendChild(row);
    })(arr[i]);
  }
};

window.syncHistory = function() {
  fetch("/api/get_history", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone: window.arianState.userPhone, session_id: window.arianState.sessionId })
  })
  .then(function(r) { return r.json(); })
  .then(function(d) {
    var box = document.getElementById("chat-box");
    if (box && d && d.status === "success" && d.history && d.history.length > 0) {
      box.innerHTML = "";
      for (var i = 0; i < d.history.length; i++) {
        if (d.history[i].role === "user") {
          box.innerHTML += '<div class="msg-wrapper user"><div class="msg user-msg">' + d.history[i].content + '</div></div>';
        } else {
          window.addBotMsg(box, d.history[i].content);
        }
      }
      box.scrollTop = box.scrollHeight;
    }
  }).catch(function() {});
};

window.syncSessions = function() {
  fetch("/api/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone: window.arianState.userPhone })
  })
  .then(function(r) { return r.json(); })
  .then(function(d) {
    if (d && d.sessions && d.sessions.length > 0) {
      var found = false;
      for (var i = 0; i < d.sessions.length; i++) {
        if (d.sessions[i].id === window.arianState.sessionId) found = true;
      }
      if (!found) window.arianState.sessionId = d.sessions[0].id;
      window.renderSessionList(d.sessions);
    }
    window.syncHistory();
  }).catch(function() {});
};

window.newChatAction = function() {
  var nid = "chat-" + Date.now();
  window.arianState.sessionId = nid;
  window.openTab("chat");
  fetch("/api/sessions/create", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone: window.arianState.userPhone, session_id: nid, title: "گفتگوی جدید" })
  }).then(window.syncSessions).catch(function() {});
};

window.clearChatHistory = function() {
  fetch("/api/clear_history", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone: window.arianState.userPhone, session_id: window.arianState.sessionId })
  }).then(function() {
    var box = document.getElementById("chat-box");
    if (box) box.innerHTML = '<div class="msg-wrapper bot"><div class="msg bot-msg">تاریخچه پاک شد.</div></div>';
  }).catch(function() {});
};

window.exportChatTxt = function() {
  var lines = [];
  var ws = document.querySelectorAll("#chat-box .msg-wrapper");
  for (var i = 0; i < ws.length; i++) {
    var m = ws[i].querySelector(".msg");
    if (m) lines.push((ws[i].classList.contains("user") ? "کاربر" : "آرین چت") + ": " + String(m.innerText || "").trim());
  }
  if (!lines.length) return;
  var b = new Blob([lines.join("\n\n")], { type: "text/plain;charset=utf-8" });
  var a = document.createElement("a");
  a.href = URL.createObjectURL(b);
  a.download = "arian-chat.txt";
  a.click();
};

window.sendChat = function() {
  var ta = document.getElementById("user-msg");
  var box = document.getElementById("chat-box");
  if (!ta || !box) return;
  var txt = String(ta.value || "").trim();
  if (!txt && !window.arianState.imgsList.length) return;

  var wb = document.getElementById("welcome-box");
  if (wb) wb.remove();

  var curImgs = window.arianState.imgsList.slice();
  var ih = "";
  if (curImgs.length) {
    ih = '<div class="msg-images">' + curImgs.map(function(s) { return '<img src="' + s + '">'; }).join("") + '</div>';
  }
  box.innerHTML += '<div class="msg-wrapper user"><div class="msg user-msg">' + txt.split("\n").join("<br>") + ih + '</div></div>';
  ta.value = "";
  ta.style.height = "43px";
  window.arianState.imgsList = [];
  window.renderThumbs();

  var tid = "t-" + Date.now();
  box.innerHTML += '<div id="' + tid + '" class="msg-wrapper bot"><div class="msg bot-msg">در حال پردازش...</div></div>';
  box.scrollTop = box.scrollHeight;
  var st = document.getElementById("voice-status");
  if (st) st.textContent = "در حال دریافت پاسخ...";

  fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      phone: window.arianState.userPhone,
      session_id: window.arianState.sessionId,
      message: txt,
      images: curImgs,
      mode: (document.getElementById("ai-mode") || {}).value || "general",
      temperature: parseFloat(((document.getElementById("temp-range") || {}).value) || "0.7")
    })
  })
  .then(function(r) { return r.json(); })
  .then(function(d) {
    if (st) st.textContent = "آماده دریافت پیام یا صدا";
    var te = document.getElementById(tid);
    if (te) te.remove();
    if (d && d.status === "success") {
      window.addBotMsg(box, d.reply);
      var stat = document.getElementById("stat-texts");
      if (stat) stat.textContent = String(parseInt(stat.textContent || "0", 10) + 1);
      box.scrollTop = box.scrollHeight;
      window.syncSessions();
    } else {
      box.innerHTML += '<div class="msg-wrapper bot"><div class="msg bot-msg" style="color:#f87171;">خطا: ' + ((d && d.message) || "نامشخص") + '</div></div>';
    }
  })
  .catch(function() {
    if (st) st.textContent = "آماده دریافت پیام یا صدا";
    var te = document.getElementById(tid);
    if (te) te.remove();
    box.innerHTML += '<div class="msg-wrapper bot"><div class="msg bot-msg" style="color:#f87171;">خطا در ارتباط با سرور.</div></div>';
  });
};

window.makeImage = function() {
  var prInp = document.getElementById("img-prompt");
  var res = document.getElementById("image-result");
  if (!prInp || !res) return;
  var pr = String(prInp.value || "").trim();
  if (!pr) return;
  res.innerHTML = "<p style='color:var(--text-muted);margin-top:15px;'>در حال رندر تصویر...</p>";
  fetch("/api/image", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      prompt: pr,
      style: window.arianState.imgStyle,
      width: window.arianState.imgW,
      height: window.arianState.imgH,
      phone: window.arianState.userPhone
    })
  })
  .then(function(r) { return r.json(); })
  .then(function(d) {
    if (d && d.status === "success") {
      res.innerHTML = '<img src="' + d.image_url + '" /><br><a href="' + d.image_url + '" target="_blank" download="arian-ai-image.png" class="download-img-btn">دانلود تصویر</a>';
      var th = document.createElement("img");
      th.src = d.image_url;
      th.onclick = function() {
        res.innerHTML = '<img src="' + d.image_url + '" /><br><a href="' + d.image_url + '" target="_blank" download="arian-ai-image.png" class="download-img-btn">دانلود تصویر</a>';
      };
      var gal = document.getElementById("image-gallery");
      if (gal) gal.prepend(th);
      var si = document.getElementById("stat-images");
      if (si) si.textContent = String(parseInt(si.textContent || "0", 10) + 1);
    }
  }).catch(function() {});
};
</script>
</head>
<body>
<div id="camera-modal">
<video id="camera-stream" autoplay playsinline></video>
<div class="camera-actions">
<button type="button" class="send-btn" onclick="window.camCapture()">ثبت عکس</button>
<button type="button" class="send-btn" style="background:#ef4444;" onclick="window.camClose()">بستن</button>
</div>
</div>

<aside id="sidebar">
<div class="brand"><div class="ai-quantum-logo"></div><span>هوش مصنوعی آرین</span></div>
<button type="button" class="new-chat-btn" onclick="window.newChatAction()"><span>+ گفتگوی جدید</span></button>
<div class="sessions-list" id="sessions-list"></div>
<ul class="menu-list">
<li class="menu-item active" id="nav-chat" onclick="window.openTab('chat')"><span>چت هوشمند</span></li>
<li class="menu-item" id="nav-image" onclick="window.openTab('image')"><span>استودیوی تصویر</span></li>
<div class="menu-divider"></div>
<li class="menu-item" onclick="window.exportChatTxt()"><span>خروجی متن گفتگو</span></li>
<li class="menu-item" onclick="window.clearChatHistory()"><span>پاک کردن گفتگو</span></li>
</ul>
<div class="option-box">
<label for="temp-range"><span>خلاقیت پاسخ:</span><span id="temp-val">0.7</span></label>
<input type="range" id="temp-range" min="0.1" max="1.2" step="0.1" value="0.7" oninput="document.getElementById('temp-val').textContent=this.value">
</div>
<div class="stats-card">
<div>آمار فعالیت شما</div>
<div class="stats-row"><span>پیام‌ها:</span><span id="stat-texts">0</span></div>
<div class="stats-row"><span>تصاویر ساخته شده:</span><span id="stat-images">0</span></div>
</div>
<div class="menu-item" onclick="window.location.href='/'"><span>خروج از حساب</span></div>
</aside>

<main id="main-app">
<header>
<h3 id="current-title" style="font-size:15px;">چت هوشمند و تحلیل</h3>
<div class="header-controls">
<input type="text" id="chat-search" class="search-input" placeholder="جستجو در چت..." oninput="window.searchChat(this.value)">
<select id="ai-mode" class="mode-select">
<option value="general">دستیار همه‌کاره</option>
<option value="coder">برنامه‌نویس حرفه‌ای</option>
<option value="teacher">معلم و توضیح ساده</option>
<option value="creative">ایده‌پرداز و نویسنده</option>
<option value="analyst">تحلیل‌گر دقیق</option>
<option value="concise">کوتاه و مستقیم</option>
</select>
<button type="button" class="header-icon-btn" onclick="window.shareReply()"><span class="share-label">اشتراک</span></button>
<button type="button" class="header-icon-btn" onclick="window.toggleTheme()"><span id="theme-icon">☀️</span></button>
<div class="user-badge"><span id="display-name">کاربر</span></div>
</div>
</header>

<div id="pinned-bar" class="pinned-bar hidden">
<div id="pinned-text">پیام پین‌شده: </div>
<button type="button" class="session-del" onclick="document.getElementById('pinned-bar').classList.add('hidden')">✕</button>
</div>

<div id="chat-tab" class="content-area active">
<div class="chat-box" id="chat-box">
<div class="welcome-box" id="welcome-box">
<h2>سلام! چطور می‌توانم کمکتان کنم؟</h2>
<p>چند عکس بفرستید، با صدا تایپ کنید، حالت پاسخ را تغییر دهید یا از پیشنهادهای زیر شروع کنید:</p>
<div class="quick-prompts">
<div class="prompt-chip" onclick="window.usePrompt('این تصاویر را با هم مقایسه کن و نکات مهمشان را بگو.')">مقایسه و تحلیل چند تصویر</div>
<div class="prompt-chip" onclick="window.usePrompt('یک ایده خلاقانه برای کسب‌وکار یا تولید محتوا به من بده.')">ایده‌پردازی خلاقانه</div>
<div class="prompt-chip" onclick="window.usePrompt('این متن یا کد را بررسی کن و نسخه بهینه‌ترش را بنویس:')">بررسی و اصلاح کد یا متن</div>
<div class="prompt-chip" onclick="window.usePrompt('یک برنامه روزانه منظم برای مطالعه و کار به من پیشنهاد بده.')">برنامه‌ریزی روزانه</div>
</div>
</div>
</div>

<div class="chat-input-wrapper">
<div class="status-hint">
<span id="voice-status">آماده دریافت پیام یا صدا</span>
<div>
<button type="button" class="mini-link-btn" onclick="window.stopSpeech()">توقف خواندن</button>
<button type="button" class="mini-link-btn" onclick="window.clearDraft()">پاک‌سازی متن</button>
</div>
</div>
<div id="preview-box" class="preview-container hidden"></div>
<div class="chat-input-area">
<input type="file" id="file-input" accept="image/*" multiple class="hidden" onchange="window.onFilesSelected(this)">
<button type="button" class="icon-btn" onclick="document.getElementById('file-input').click()">📎</button>
<button type="button" class="icon-btn" onclick="window.openCam()">📷</button>
<button type="button" class="icon-btn" id="mic-btn" onclick="window.toggleMic()">🎤</button>
<textarea id="user-msg" rows="1" placeholder="پیام خود را بنویسید..." oninput="window.growBox(this)" onkeydown="window.onMsgKey(event)"></textarea>
<button type="button" class="send-btn" onclick="window.sendChat()">ارسال</button>
</div>
</div>
</div>

<div id="image-tab" class="content-area">
<div class="image-studio">
<div class="studio-card">
<h2 style="margin-bottom:8px;font-size:19px;">استودیوی تولید تصویر پیشرفته</h2>
<p style="color:var(--text-muted);margin-bottom:13px;font-size:13px;">ایده را به فارسی بنویسید، سبک و نسبت تصویر را انتخاب کنید:</p>
<input type="text" id="img-prompt" placeholder="مثلاً: یک فضانورد ایرانی روی مریخ در غروب آفتاب...">
<div class="style-pills" id="style-pills">
<div class="style-pill active" onclick="window.pickStyle(this,'photorealistic, ultra detailed, 8k, cinematic lighting')">واقع‌گرایانه</div>
<div class="style-pill" onclick="window.pickStyle(this,'anime style, vibrant colors, studio ghibli inspired, detailed')">انیمه</div>
<div class="style-pill" onclick="window.pickStyle(this,'3d render, unreal engine 5, octane render, smooth lighting')">سه‌بعدی</div>
<div class="style-pill" onclick="window.pickStyle(this,'cyberpunk, neon lights, futuristic city, sci-fi')">سایبرپانک</div>
<div class="style-pill" onclick="window.pickStyle(this,'digital oil painting, artistic brushstrokes, masterpiece')">نقاشی دیجیتال</div>
</div>
<div class="style-pills" id="ratio-pills">
<div class="style-pill active" onclick="window.pickRatio(this,1024,1024)">مربعی</div>
<div class="style-pill" onclick="window.pickRatio(this,768,1280)">عمودی</div>
<div class="style-pill" onclick="window.pickRatio(this,1280,768)">افقی</div>
</div>
<button type="button" class="studio-btn" onclick="window.makeImage()">ساخت و رندر تصویر</button>
<div id="image-result"></div>
<div class="gallery-grid" id="image-gallery"></div>
</div>
</div>
</div>
</main>

<script>
(function() {
  var params = new URLSearchParams(window.location.search);
  window.arianState.userName = params.get("name") || "کاربر";
  window.arianState.userPhone = params.get("phone") || "09000000000";
  var dn = document.getElementById("display-name");
  if (dn) dn.textContent = window.arianState.userName;
  window.renderSessionList([{ id: "default", title: "گفتگوی اول" }]);
  fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: window.arianState.userName, phone: window.arianState.userPhone })
  })
  .then(function(r) { return r.json(); })
  .then(function(d) {
    if (d) {
      var st = document.getElementById("stat-texts");
      var si = document.getElementById("stat-images");
      if (st) st.textContent = String(d.text_count || 0);
      if (si) si.textContent = String(d.image_count || 0);
    }
    window.syncSessions();
  }).catch(function() {});
})();
</script>
</body>
</html>"""


@app.route("/")
def home():
    return render_template_string(LOGIN_PAGE)


@app.route("/do-login", methods=["POST"])
def do_login():
    name = (request.form.get("name") or "").strip() or "کاربر"
    phone = (request.form.get("phone") or "").strip() or "09000000000"
    return redirect(f"/app?name={urllib.parse.quote(name)}&phone={urllib.parse.quote(phone)}")


@app.route("/app")
def chat_page():
    return render_template_string(APP_PAGE)


@app.route("/api/login", methods=["POST"])
def login():
    data = request.json or {}
    name = (data.get("name") or "").strip() or "کاربر"
    phone = (data.get("phone") or "").strip() or "09000000000"
    try:
        conn = get_db()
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
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT id, title FROM sessions WHERE phone = ? ORDER BY created_at DESC", (phone,))
        rows = cursor.fetchall()
        conn.close()
        return jsonify({"status": "success", "sessions": [{"id": r[0], "title": r[1]} for r in rows]})
    except Exception:
        return jsonify({"status": "success", "sessions": []})


@app.route("/api/sessions/create", methods=["POST"])
def create_session_api():
    data = request.json or {}
    phone = data.get("phone")
    sid = data.get("session_id") or f"chat-{int(datetime.datetime.now().timestamp())}"
    title = (data.get("title") or "گفتگوی جدید").strip()
    try:
        conn = get_db()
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
        conn = get_db()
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
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT role, content FROM chat_history WHERE phone = ? AND session_id = ? ORDER BY id ASC",
            (phone, sid),
        )
        rows = cursor.fetchall()
        conn.close()
        return jsonify({"status": "success", "history": [{"role": r[0], "content": r[1]} for r in rows]})
    except Exception:
        return jsonify({"status": "success", "history": []})


@app.route("/api/clear_history", methods=["POST"])
def clear_history():
    data = request.json or {}
    phone = data.get("phone")
    sid = data.get("session_id") or "default"
    try:
        conn = get_db()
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
    temperature = data.get("temperature", 0.7)
    imgs_base64 = data.get("images") or []
    if not imgs_base64 and data.get("image"):
        imgs_base64 = [data.get("image")]

    try:
        conn = get_db()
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

        reply = get_gemini_model_and_chat(gemini_history, message, pil_images, mode=mode, temperature=temperature)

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
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET image_count = image_count + 1 WHERE phone = ?", (phone,))
            conn.commit()
            conn.close()

        return jsonify({"status": "success", "image_url": image_url})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
