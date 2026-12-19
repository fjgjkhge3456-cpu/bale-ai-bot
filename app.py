from flask import Flask, render_template_string, request, jsonify, redirect, make_response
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

FREE_DAILY_LIMIT = 5
VIP_DAILY_LIMIT = 10
SUBSCRIPTION_PRICE = "400,000 تومان"
CARD_NUMBER = "6037991241576150"
RUBIKA_ID = "@Aryanyasin13911394"
ADMIN_PIN = "1391"
GOOGLE_VERIFICATION_META = '<meta name="google-site-verification" content="M-a5wGrn-_9OnJ9qESgr4VKnHcgN8ECNlWJ2uoXQm-8" />'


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
    "translator": "تو یک مترجم حرفه‌ای فارسی و انگلیسی هستی. متون را روان، دقیق و متناسب با لحن اصلی ترجمه کن و در صورت نیاز نکات ظریف را توضیح بده.",
    "strategist": "تو یک مشاور استراتژی و کسب‌وکار هستی. راهکارهای عملی، گام‌به‌گام، واقع‌بینانه و قابل اجرا ارائه بده.",
}

RESPONSE_LANGUAGES = {
    "fa": "پاسخ را به زبان فارسی روان و استاندارد بنویس.",
    "en": "Write the response clearly in English.",
    "bilingual": "پاسخ را به صورت دو زبانه (ابتدا فارسی و سپس ترجمه یا خلاصه انگلیسی) ارائه بده.",
}


def get_gemini_model_and_chat(
    gemini_history,
    message,
    image_objs=None,
    mode="general",
    temperature=0.7,
    max_tokens=2048,
    custom_prompt="",
    lang="fa",
):
    global global_key_index
    keys_list = get_api_keys()
    total_keys = len(keys_list)
    image_objs = image_objs or []
    system_instruction = SYSTEM_MODES.get(mode, SYSTEM_MODES["general"])
    system_instruction = f"{system_instruction}\n{RESPONSE_LANGUAGES.get(lang, RESPONSE_LANGUAGES['fa'])}"
    if custom_prompt:
        system_instruction = f"{system_instruction}\nدستور تکمیلی کاربر: {custom_prompt}"
    temp_val = float(temperature) if temperature is not None else 0.7
    max_out = int(max_tokens) if max_tokens is not None else 2048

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
                generation_config={
                    "temperature": temp_val,
                    "max_output_tokens": max_out,
                },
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


def today_str():
    return datetime.date.today().isoformat()


def get_db():
    conn = sqlite3.connect("database.db", timeout=30, check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA busy_timeout=30000;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            phone TEXT PRIMARY KEY,
            name TEXT,
            text_count INT,
            image_count INT,
            last_login TEXT,
            is_vip INT DEFAULT 0,
            vip_expires TEXT DEFAULT '',
            daily_date TEXT DEFAULT '',
            daily_used INT DEFAULT 0,
            is_blocked INT DEFAULT 0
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
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS subscription_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT,
            name TEXT,
            tracking_note TEXT,
            created_at TEXT,
            status TEXT
        )
    """)

    cursor.execute("PRAGMA table_info(users)")
    existing_cols = {row[1] for row in cursor.fetchall()}
    migrations = [
        ("is_vip", "INT DEFAULT 0"),
        ("vip_expires", "TEXT DEFAULT ''"),
        ("daily_date", "TEXT DEFAULT ''"),
        ("daily_used", "INT DEFAULT 0"),
        ("is_blocked", "INT DEFAULT 0"),
    ]
    for col_name, col_def in migrations:
        if col_name not in existing_cols:
            cursor.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")

    conn.commit()
    return conn


def get_user_quota_info(cursor, phone, name="کاربر"):
    now_date = today_str()
    cursor.execute(
        "SELECT name, text_count, image_count, is_vip, vip_expires, daily_date, daily_used, is_blocked FROM users WHERE phone = ?",
        (phone,),
    )
    row = cursor.fetchone()
    if not row:
        cursor.execute(
            "INSERT INTO users (phone, name, text_count, image_count, last_login, is_vip, vip_expires, daily_date, daily_used, is_blocked) VALUES (?, ?, 0, 0, ?, 0, '', ?, 0, 0)",
            (phone, name, str(datetime.datetime.now()), now_date),
        )
        is_vip, vip_expires, daily_used, text_count, image_count, is_blocked = 0, "", 0, 0, 0, 0
    else:
        db_name, text_count, image_count, is_vip, vip_expires, daily_date, daily_used, is_blocked = row
        text_count = text_count or 0
        image_count = image_count or 0
        is_vip = int(is_vip or 0)
        vip_expires = vip_expires or ""
        daily_used = int(daily_used or 0)
        is_blocked = int(is_blocked or 0)

        if is_vip == 1 and vip_expires:
            try:
                exp_date = datetime.date.fromisoformat(vip_expires)
                if datetime.date.today() > exp_date:
                    is_vip = 0
                    vip_expires = ""
                    cursor.execute(
                        "UPDATE users SET is_vip = 0, vip_expires = '' WHERE phone = ?",
                        (phone,),
                    )
            except Exception:
                pass

        if daily_date != now_date:
            daily_used = 0
            cursor.execute(
                "UPDATE users SET daily_date = ?, daily_used = 0 WHERE phone = ?",
                (now_date, phone),
            )

    daily_limit = VIP_DAILY_LIMIT if is_vip == 1 else FREE_DAILY_LIMIT
    remaining = 0 if is_blocked == 1 else max(0, daily_limit - daily_used)
    return {
        "name": name,
        "text_count": text_count,
        "image_count": image_count,
        "is_vip": is_vip == 1,
        "vip_expires": vip_expires,
        "daily_limit": daily_limit,
        "daily_used": daily_used,
        "remaining": remaining,
        "is_blocked": is_blocked == 1,
        "price": SUBSCRIPTION_PRICE,
        "card_number": CARD_NUMBER,
        "rubika_id": RUBIKA_ID,
    }


LOGIN_PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
__GOOGLE_META__
<title>هوش مصنوعی آرین | چت هوشمند و تولید تصویر با هوش مصنوعی</title>
<meta name="description" content="سامانه هوش مصنوعی آرین برای چت هوشمند فارسی، تحلیل تصویر، برنامه‌نویسی، ترجمه و تولید تصویر با هوش مصنوعی.">
<meta name="keywords" content="هوش مصنوعی, هوش مصنوعی فارسی, چت هوش مصنوعی, تولید تصویر با هوش مصنوعی, هوش مصنوعی آرین">
<meta name="robots" content="index, follow">
<meta property="og:title" content="هوش مصنوعی آرین">
<meta property="og:description" content="دستیار هوش مصنوعی فارسی برای چت، تحلیل عکس و ساخت تصویر.">
<meta property="og:type" content="website">
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "WebApplication",
  "name": "هوش مصنوعی آرین",
  "applicationCategory": "AIApplication",
  "inLanguage": "fa",
  "description": "سامانه هوش مصنوعی فارسی برای چت هوشمند، تحلیل تصویر و تولید تصویر"
}
</script>
<style>
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; font-family: Tahoma, sans-serif; }
body { background: #090d16; color: #f8fafc; min-height: 100vh; display: flex; justify-content: center; align-items: center; padding: 16px; }
.box { background: #151e32; border: 1px solid #1f2937; border-radius: 20px; padding: 32px 24px; width: 100%; max-width: 410px; text-align: center; box-shadow: 0 20px 50px rgba(0,0,0,0.45); }
h1 { font-size: 21px; margin-bottom: 8px; }
p { color: #94a3b8; font-size: 13px; margin-bottom: 18px; line-height: 1.7; }
input { width: 100%; padding: 12px 14px; margin-bottom: 10px; background: #0d1322; border: 1px solid #1f2937; border-radius: 12px; color: #f8fafc; font-size: 14px; outline: none; }
input:focus { border-color: #6366f1; }
button { width: 100%; padding: 13px; margin-top: 6px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: #fff; border: none; border-radius: 12px; font-size: 15px; font-weight: bold; cursor: pointer; }
.note { margin-top: 14px; font-size: 12px; color: #94a3b8; line-height: 1.7; }
</style>
</head>
<body>
<div class="box">
<h1>هوش مصنوعی آرین</h1>
<p>دستیار هوش مصنوعی فارسی برای چت هوشمند، تحلیل تصویر و ساخت تصویر (سقف رایگان: ۵ پیام در روز)</p>
<form action="/do-login" method="POST">
<input type="text" name="name" placeholder="نام و نام خانوادگی" required>
<input type="text" name="phone" placeholder="شماره تلفن (مثلا 09123456789)" required>
<button type="submit">ورود به سامانه هوش مصنوعی</button>
</form>
<div class="note">با خرید اشتراک ماهانه ۴۰۰,۰۰۰ تومان، سقف به ۱۰ پیام در روز می‌رسد.</div>
</div>
</body>
</html>"""


ADMIN_PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="robots" content="noindex, nofollow">
<title>پنل مدیریت اشتراک آرین</title>
<style>
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; font-family: Tahoma, sans-serif; }
body { background: #090d16; color: #f8fafc; min-height: 100vh; padding: 20px; }
.wrap { max-width: 1040px; margin: 0 auto; }
.card { background: #151e32; border: 1px solid #1f2937; border-radius: 16px; padding: 18px; margin-bottom: 16px; }
h1 { font-size: 20px; margin-bottom: 6px; }
h2 { font-size: 16px; margin-bottom: 12px; }
p.sub { color: #94a3b8; font-size: 13px; margin-bottom: 14px; }
.row { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
input, select { padding: 10px 12px; background: #0d1322; border: 1px solid #1f2937; border-radius: 10px; color: #f8fafc; font-size: 13px; outline: none; }
button { padding: 9px 13px; border: none; border-radius: 10px; font-weight: bold; font-size: 12px; cursor: pointer; color: #fff; background: #6366f1; }
button.green { background: #10b981; }
button.red { background: #ef4444; }
button.amber { background: #d97706; }
button.gray { background: #334155; }
table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }
th, td { border-bottom: 1px solid #1f2937; padding: 10px 8px; text-align: right; }
th { color: #94a3b8; font-weight: bold; }
.badge-vip { background: rgba(16, 185, 129, 0.2); color: #34d399; padding: 3px 8px; border-radius: 8px; }
.badge-free { background: rgba(148, 163, 184, 0.2); color: #cbd5e1; padding: 3px 8px; border-radius: 8px; }
.badge-blk { background: rgba(239, 68, 68, 0.2); color: #f87171; padding: 3px 8px; border-radius: 8px; }
.msg { margin-top: 10px; font-size: 13px; color: #34d399; }
.act-group { display: flex; gap: 5px; flex-wrap: wrap; }
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
      <div>
        <h1>پنل مدیریت و ارتقای اشتراک آرین</h1>
        <p class="sub" style="margin-bottom:0;">فعال‌سازی اشتراک ماهانه ۴۰۰,۰۰۰ تومان (۱۰ پیام در روز) پس از تایید رسید در روبیکا (@Aryanyasin13911394)</p>
      </div>
      <div class="row">
        <input type="password" id="admin-pin" placeholder="رمز ادمین (پیش‌فرض: 1391)" value="1391">
        <button type="button" class="gray" id="btn-load">بارگذاری اطلاعات</button>
        <a href="/app" style="color:#93c5fd;font-size:13px;text-decoration:none;">بازگشت به اپ</a>
      </div>
    </div>
  </div>

  <div class="card">
    <h2>ارتقا یا تغییر سریع وضعیت کاربر با شماره تلفن</h2>
    <div class="row">
      <input type="text" id="target-phone" placeholder="شماره تلفن کاربر (مثلا 09123456789)">
      <input type="text" id="target-name" placeholder="نام کاربر (اختیاری)">
      <input type="number" id="target-days" value="30" min="1" max="365" style="width:95px;" title="تعداد روز اعتبار">
      <button type="button" class="green" id="btn-grant-vip">ارتقا به ویژه (۱۰ پیام/روز)</button>
      <button type="button" class="red" id="btn-revoke-vip">تبدیل به عادی (۵ پیام/روز)</button>
    </div>
    <div class="msg" id="admin-msg"></div>
  </div>

  <div class="card">
    <h2>لیست کاربران ثبت‌شده</h2>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>شماره تلفن</th>
            <th>نام</th>
            <th>وضعیت</th>
            <th>انقضا</th>
            <th>مصرف امروز</th>
            <th>کل پیام‌ها</th>
            <th>عملیات</th>
          </tr>
        </thead>
        <tbody id="users-tbody"></tbody>
      </table>
    </div>
  </div>

  <div class="card">
    <h2>درخواست‌های ثبت‌شده خرید اشتراک</h2>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>شناسه</th>
            <th>شماره تلفن</th>
            <th>نام</th>
            <th>توضیح / کد پیگیری</th>
            <th>زمان ثبت</th>
            <th>وضعیت</th>
            <th>عملیات</th>
          </tr>
        </thead>
        <tbody id="reqs-tbody"></tbody>
      </table>
    </div>
  </div>
</div>

<script>
(function() {
  function byId(id) { return document.getElementById(id); }
  function pin() { return String((byId("admin-pin") || {}).value || "").trim(); }

  function showAdminMsg(text, isErr) {
    var el = byId("admin-msg");
    el.style.color = isErr ? "#f87171" : "#34d399";
    el.textContent = text;
  }

  function callAdmin(url, payload, onOk) {
    payload.pin = pin();
    fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    })
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (!d || d.status !== "success") {
        showAdminMsg((d && d.message) || "خطا در انجام عملیات", true);
        return;
      }
      if (onOk) onOk(d);
    })
    .catch(function() {
      showAdminMsg("خطا در ارتباط با سرور", true);
    });
  }

  function loadAll() {
    callAdmin("/api/admin/dashboard", {}, function(d) {
      showAdminMsg("اطلاعات با موفقیت به‌روزرسانی شد", false);

      var ut = byId("users-tbody");
      ut.innerHTML = "";
      (d.users || []).forEach(function(u) {
        var tr = document.createElement("tr");
        var badge = u.is_blocked
          ? '<span class="badge-blk">مسدود</span>'
          : (u.is_vip ? '<span class="badge-vip">ویژه (10/روز)</span>' : '<span class="badge-free">عادی (5/روز)</span>');
        tr.innerHTML =
          '<td>' + u.phone + '</td>' +
          '<td>' + u.name + '</td>' +
          '<td>' + badge + '</td>' +
          '<td>' + (u.vip_expires || "-") + '</td>' +
          '<td>' + u.daily_used + ' / ' + (u.is_vip ? 10 : 5) + '</td>' +
          '<td>' + u.text_count + '</td>' +
          '<td><div class="act-group"></div></td>';

        var grp = tr.querySelector(".act-group");

        var bVip = document.createElement("button");
        bVip.type = "button"; bVip.className = "green";
        bVip.textContent = "ویژه 30 روزه";
        bVip.addEventListener("click", function() {
          callAdmin("/api/admin/set_vip", { phone: u.phone, name: u.name, is_vip: 1, days: 30 }, function(res) {
            showAdminMsg(res.message, false); loadAll();
          });
        });
        grp.appendChild(bVip);

        if (u.is_vip) {
          var bFree = document.createElement("button");
          bFree.type = "button"; bFree.className = "gray";
          bFree.textContent = "عادی";
          bFree.addEventListener("click", function() {
            callAdmin("/api/admin/set_vip", { phone: u.phone, name: u.name, is_vip: 0, days: 0 }, function(res) {
              showAdminMsg(res.message, false); loadAll();
            });
          });
          grp.appendChild(bFree);
        }

        var bReset = document.createElement("button");
        bReset.type = "button"; bReset.className = "amber";
        bReset.textContent = "ریست امروز";
        bReset.addEventListener("click", function() {
          callAdmin("/api/admin/reset_daily", { phone: u.phone }, function(res) {
            showAdminMsg(res.message, false); loadAll();
          });
        });
        grp.appendChild(bReset);

        var bBlk = document.createElement("button");
        bBlk.type = "button"; bBlk.className = "red";
        bBlk.textContent = u.is_blocked ? "رفع مسدودیت" : "مسدود";
        bBlk.addEventListener("click", function() {
          callAdmin("/api/admin/toggle_block", { phone: u.phone, block: u.is_blocked ? 0 : 1 }, function(res) {
            showAdminMsg(res.message, false); loadAll();
          });
        });
        grp.appendChild(bBlk);

        ut.appendChild(tr);
      });

      var rt = byId("reqs-tbody");
      rt.innerHTML = "";
      (d.requests || []).forEach(function(req) {
        var tr = document.createElement("tr");
        tr.innerHTML =
          '<td>' + req.id + '</td>' +
          '<td>' + req.phone + '</td>' +
          '<td>' + req.name + '</td>' +
          '<td>' + (req.tracking_note || "-") + '</td>' +
          '<td>' + req.created_at + '</td>' +
          '<td>' + req.status + '</td>' +
          '<td><div class="act-group"></div></td>';

        var grp = tr.querySelector(".act-group");
        var bOk = document.createElement("button");
        bOk.type = "button"; bOk.className = "green";
        bOk.textContent = "تایید 30 روزه";
        bOk.addEventListener("click", function() {
          callAdmin("/api/admin/set_vip", { phone: req.phone, name: req.name, is_vip: 1, days: 30, req_id: req.id }, function(res) {
            showAdminMsg(res.message, false); loadAll();
          });
        });
        var bNo = document.createElement("button");
        bNo.type = "button"; bNo.className = "red";
        bNo.textContent = "رد";
        bNo.addEventListener("click", function() {
          callAdmin("/api/admin/reject_request", { req_id: req.id }, function(res) {
            showAdminMsg(res.message, false); loadAll();
          });
        });
        grp.appendChild(bOk); grp.appendChild(bNo);
        rt.appendChild(tr);
      });
    });
  }

  byId("btn-load").addEventListener("click", loadAll);
  byId("btn-grant-vip").addEventListener("click", function() {
    callAdmin("/api/admin/set_vip", {
      phone: String(byId("target-phone").value || "").trim(),
      name: String(byId("target-name").value || "").trim(),
      is_vip: 1,
      days: parseInt(byId("target-days").value || "30", 10) || 30
    }, function(res) { showAdminMsg(res.message, false); loadAll(); });
  });
  byId("btn-revoke-vip").addEventListener("click", function() {
    callAdmin("/api/admin/set_vip", {
      phone: String(byId("target-phone").value || "").trim(),
      name: String(byId("target-name").value || "").trim(),
      is_vip: 0,
      days: 0
    }, function(res) { showAdminMsg(res.message, false); loadAll(); });
  });

  loadAll();
})();
</script>
</body>
</html>"""


APP_PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
__GOOGLE_META__
<title>هوش مصنوعی آرین | چت هوشمند و استودیوی تصویر</title>
<meta name="description" content="چت هوشمند فارسی، تحلیل چند تصویر، تایپ صوتی، تنظیم لحن و خلاقیت پاسخ و استودیوی تولید تصویر با هوش مصنوعی آرین.">
<meta name="keywords" content="هوش مصنوعی, هوش مصنوعی فارسی, چت با هوش مصنوعی, تولید تصویر, استودیوی تصویر, هوش مصنوعی آرین">
<meta name="robots" content="index, follow">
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
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; font-family: Tahoma, 'Segoe UI', sans-serif; }
body { background-color: var(--bg-color); color: var(--text-main); height: 100vh; display: flex; overflow: hidden; }
aside { width: 305px; background: var(--sidebar-bg); border-left: 1px solid var(--border-color); display: flex; flex-direction: column; padding: 14px 12px; flex-shrink: 0; overflow-y: auto; }
.brand { font-size: 15.5px; font-weight: bold; margin-bottom: 10px; display: flex; align-items: center; gap: 10px; }
.ai-quantum-logo { width: 35px; height: 35px; background: radial-gradient(circle, #3b82f6 0%, #1e1b4b 85%); border-radius: 12px; border: 1.5px solid #a855f7; position: relative; flex-shrink: 0; }
.ai-quantum-logo::after { content: ''; position: absolute; width: 8px; height: 8px; background: #ffffff; border-radius: 50%; top: 50%; left: 50%; transform: translate(-50%, -50%); }
.plan-banner { background: var(--accent-soft); border: 1px solid var(--border-color); border-radius: 12px; padding: 9px 11px; margin-bottom: 10px; font-size: 12px; }
.plan-banner-top { display: flex; justify-content: space-between; align-items: center; font-weight: bold; margin-bottom: 5px; }
.vip-badge { background: #10b981; color: #fff; padding: 2px 7px; border-radius: 8px; font-size: 10.5px; }
.free-badge { background: #6366f1; color: #fff; padding: 2px 7px; border-radius: 8px; font-size: 10.5px; }
.quota-bar { height: 6px; background: rgba(148, 163, 184, 0.25); border-radius: 99px; overflow: hidden; margin-top: 6px; }
.quota-fill { height: 100%; background: linear-gradient(90deg, #6366f1, #10b981); width: 100%; transition: width 0.25s ease; }
.new-chat-btn { width: 100%; padding: 10px 14px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none; border-radius: 12px; font-size: 13px; font-weight: bold; cursor: pointer; margin-bottom: 9px; }
.sessions-list { display: flex; flex-direction: column; gap: 5px; max-height: 115px; overflow-y: auto; margin-bottom: 9px; }
.session-item { padding: 8px 10px; border-radius: 10px; background: var(--input-bg); color: var(--text-muted); font-size: 12px; cursor: pointer; display: flex; justify-content: space-between; align-items: center; gap: 6px; border: 1px solid transparent; }
.session-item.active { border-color: var(--accent-color); color: var(--text-main); background: var(--accent-soft); }
.session-title { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.session-actions { display: flex; gap: 4px; }
.mini-act { background: transparent; border: none; color: var(--text-muted); cursor: pointer; font-size: 11px; padding: 2px 4px; border-radius: 6px; }
.mini-act:hover { color: var(--text-main); background: var(--accent-soft); }
.menu-list { list-style: none; display: flex; flex-direction: column; gap: 4px; margin-bottom: 8px; }
.menu-item { padding: 9px 12px; border-radius: 11px; cursor: pointer; display: flex; align-items: center; gap: 9px; color: var(--text-muted); font-size: 12.5px; border: none; background: transparent; width: 100%; text-align: right; text-decoration: none; }
.menu-item:hover { background: var(--accent-soft); color: var(--text-main); }
.menu-item.active { background: var(--accent-color); color: white; font-weight: bold; }
.menu-item.sub-highlight { border: 1px solid rgba(16, 185, 129, 0.45); color: #34d399; }
body.light-theme .menu-item.sub-highlight { color: #059669; }
.menu-divider { height: 1px; background: var(--border-color); margin: 5px 0; }
.option-box { background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; padding: 8px 10px; margin-bottom: 7px; font-size: 12px; color: var(--text-muted); }
.option-box label { display: flex; justify-content: space-between; margin-bottom: 4px; color: var(--text-main); }
.option-box input[type="range"] { width: 100%; accent-color: var(--accent-color); cursor: pointer; }
.option-box select, .option-box textarea { width: 100%; background: var(--sidebar-bg); color: var(--text-main); border: 1px solid var(--border-color); border-radius: 8px; padding: 6px 8px; font-size: 11.5px; outline: none; }
.option-box textarea { resize: vertical; min-height: 42px; max-height: 85px; }
.stats-card { background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; padding: 9px 10px; margin-bottom: 8px; font-size: 12px; color: var(--text-muted); }
.stats-row { display: flex; justify-content: space-between; margin-top: 4px; color: var(--text-main); font-weight: bold; }
main { flex-grow: 1; display: flex; flex-direction: column; height: 100%; background: var(--bg-color); min-width: 0; }
header { padding: 10px 15px; border-bottom: 1px solid var(--border-color); display: flex; justify-content: space-between; align-items: center; gap: 8px; background: var(--sidebar-bg); }
.header-controls { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.search-input { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); padding: 7px 10px; border-radius: 10px; font-size: 12px; outline: none; width: 120px; }
.mode-select { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); padding: 7px 9px; border-radius: 10px; font-size: 12px; outline: none; cursor: pointer; }
.header-icon-btn { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); height: 34px; padding: 0 10px; border-radius: 10px; cursor: pointer; font-size: 12px; }
.header-icon-btn:hover { border-color: var(--accent-color); }
.user-badge { background: var(--input-bg); padding: 6px 11px; border-radius: 20px; font-size: 12px; border: 1px solid var(--border-color); }
.pinned-bar { background: var(--accent-soft); border-bottom: 1px solid var(--border-color); padding: 8px 16px; font-size: 12.5px; display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.content-area { flex-grow: 1; display: none; overflow: hidden; }
.content-area.active { display: flex; flex-direction: column; }
.chat-box { flex-grow: 1; overflow-y: auto; padding: 16px 18px; display: flex; flex-direction: column; gap: 14px; }
.welcome-box { max-width: 760px; margin: auto; text-align: center; padding: 16px; }
.welcome-box h2 { font-size: 20px; margin-bottom: 8px; }
.welcome-box p { color: var(--text-muted); font-size: 13.5px; margin-bottom: 16px; }
.quick-prompts { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 9px; text-align: right; }
.prompt-chip { background: var(--sidebar-bg); border: 1px solid var(--border-color); padding: 11px 13px; border-radius: 13px; cursor: pointer; font-size: 12.5px; color: var(--text-main); text-align: right; }
.prompt-chip:hover { border-color: var(--accent-color); background: var(--accent-soft); }
.msg-wrapper { display: flex; flex-direction: column; max-width: 82%; }
.msg-wrapper.user { align-self: flex-start; }
.msg-wrapper.bot { align-self: flex-end; }
.msg { padding: 12px 15px; border-radius: 16px; line-height: 1.75; font-size: 14px; word-wrap: break-word; }
.user-msg { background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; }
.bot-msg { background: var(--bot-bubble); color: var(--text-main); border: 1px solid var(--border-color); }
.msg-actions { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
.msg-actions button { background: transparent; border: none; color: var(--text-muted); font-size: 11.5px; cursor: pointer; padding: 3px 7px; border-radius: 6px; }
.msg-actions button:hover { color: var(--text-main); background: var(--accent-soft); }
.msg-images { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.msg-images img { max-width: 175px; max-height: 175px; object-fit: cover; border-radius: 10px; }
.status-hint { font-size: 12px; color: var(--text-muted); margin-bottom: 7px; display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
.mini-link-btn { background: none; border: none; color: var(--text-muted); cursor: pointer; font-size: 11.5px; margin-right: 6px; padding: 2px 6px; border-radius: 6px; }
.mini-link-btn:hover { color: var(--text-main); background: var(--accent-soft); }
.chat-input-wrapper { background: var(--sidebar-bg); border-top: 1px solid var(--border-color); padding: 10px 16px; }
.preview-container { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; }
.preview-thumb { position: relative; width: 64px; height: 64px; border-radius: 10px; overflow: hidden; border: 1px solid var(--border-color); }
.preview-thumb img { width: 100%; height: 100%; object-fit: cover; }
.preview-thumb .remove-btn { position: absolute; top: 3px; right: 3px; background: rgba(15, 23, 42, 0.85); color: white; border: none; border-radius: 50%; width: 20px; height: 20px; font-size: 11px; cursor: pointer; }
.chat-input-area { display: flex; gap: 7px; align-items: flex-end; }
.chat-input-area textarea { flex-grow: 1; padding: 10px 13px; background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; color: var(--text-main); font-size: 14px; outline: none; resize: none; min-height: 43px; max-height: 130px; line-height: 1.5; }
.chat-input-area textarea:focus { border-color: var(--accent-color); }
.icon-btn { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); width: 43px; height: 43px; border-radius: 12px; cursor: pointer; font-size: 14px; flex-shrink: 0; }
.icon-btn:hover { border-color: var(--accent-color); }
.icon-btn.recording { background: #ef4444; color: white; border-color: #ef4444; }
.send-btn { padding: 0 17px; height: 43px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none; border-radius: 12px; cursor: pointer; font-weight: bold; flex-shrink: 0; }
#camera-modal { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.85); z-index: 2000; justify-content: center; align-items: center; flex-direction: column; padding: 16px; }
#camera-modal video { width: 100%; max-width: 500px; border-radius: 16px; }
.camera-actions { margin-top: 16px; display: flex; gap: 12px; }
.image-studio, .sub-studio { text-align: center; max-width: 840px; margin: 14px auto; width: 100%; padding: 0 16px; overflow-y: auto; }
.studio-card { background: var(--sidebar-bg); border: 1px solid var(--border-color); border-radius: 18px; padding: 20px; text-align: right; }
.prompt-row { display: flex; gap: 8px; margin-bottom: 10px; }
.studio-card input[type="text"] { width: 100%; padding: 11px 13px; background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 12px; color: var(--text-main); outline: none; font-size: 13.5px; margin-bottom: 10px; }
.prompt-row input { margin-bottom: 0; flex: 1; }
.studio-card input:focus { border-color: var(--accent-color); }
.secondary-pill-btn { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); padding: 0 13px; border-radius: 12px; cursor: pointer; font-size: 12px; white-space: nowrap; height: 42px; }
.secondary-pill-btn:hover { border-color: var(--accent-color); }
.style-pills { display: flex; flex-wrap: wrap; gap: 7px; justify-content: center; margin-bottom: 10px; }
.style-pill { background: var(--input-bg); border: 1px solid var(--border-color); color: var(--text-muted); padding: 6px 12px; border-radius: 20px; font-size: 12px; cursor: pointer; }
.style-pill.active { background: var(--accent-color); color: white; border-color: var(--accent-color); }
.studio-options-row { display: flex; gap: 10px; justify-content: center; align-items: center; flex-wrap: wrap; margin-bottom: 12px; font-size: 12.5px; color: var(--text-muted); }
.studio-options-row select { background: var(--input-bg); color: var(--text-main); border: 1px solid var(--border-color); padding: 6px 10px; border-radius: 10px; outline: none; }
.studio-btn { width: 100%; padding: 12px; background: linear-gradient(135deg, #6366f1, #4f46e5); color: white; border: none; border-radius: 12px; font-weight: bold; font-size: 14.5px; cursor: pointer; }
.sub-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin: 14px 0; }
.sub-box { background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 14px; padding: 14px; }
.sub-box.vip-box { border-color: #10b981; }
.sub-box h3 { font-size: 15px; margin-bottom: 6px; }
.price-tag { font-size: 18px; font-weight: bold; color: #34d399; margin: 8px 0; }
.copy-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; background: var(--sidebar-bg); border: 1px solid var(--border-color); padding: 10px 12px; border-radius: 12px; margin-bottom: 10px; font-size: 13px; flex-wrap: wrap; }
.steps-list { margin: 10px 0 14px 18px; color: var(--text-muted); font-size: 13px; line-height: 1.9; }
#image-result { margin-top: 16px; display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
.img-card-item { background: var(--input-bg); border: 1px solid var(--border-color); border-radius: 14px; padding: 8px; }
.img-card-item img { width: 100%; border-radius: 10px; display: block; }
.download-img-btn { display: inline-block; margin-top: 8px; padding: 6px 12px; background: #10b981; color: white; text-decoration: none; border-radius: 8px; font-size: 12px; font-weight: bold; }
.gallery-header { display: flex; justify-content: space-between; align-items: center; margin-top: 16px; font-size: 12.5px; color: var(--text-muted); }
.gallery-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(110px, 1fr)); gap: 9px; margin-top: 10px; }
.gallery-grid img { width: 100%; height: 110px; object-fit: cover; border-radius: 10px; cursor: pointer; border: 1px solid var(--border-color); }
.toast { position: fixed; bottom: 20px; left: 20px; background: #1e293b; color: #f8fafc; border: 1px solid #475569; padding: 9px 14px; border-radius: 11px; font-size: 12.5px; z-index: 3000; display: none; }
@media (max-width: 768px) {
  aside { width: 62px; padding: 11px 6px; align-items: center; }
  .brand span, .menu-item span, .stats-card, .option-box, .sessions-list, .new-chat-btn span, .session-actions, .plan-banner { display: none; }
  .user-badge, .search-input, .share-label { display: none; }
}
.hidden { display: none !important; }
</style>
</head>
<body>
<div id="toast" class="toast"></div>

<div id="camera-modal">
<video id="camera-stream" autoplay playsinline></video>
<div class="camera-actions">
<button type="button" class="send-btn" id="btn-cam-capture">ثبت عکس</button>
<button type="button" class="send-btn" style="background:#ef4444;" id="btn-cam-close">بستن</button>
</div>
</div>

<aside id="sidebar">
<div class="brand"><div class="ai-quantum-logo"></div><span>هوش مصنوعی آرین</span></div>

<div class="plan-banner">
<div class="plan-banner-top">
<span id="plan-title">طرح رایگان</span>
<span class="free-badge" id="plan-badge">۵ پیام/روز</span>
</div>
<div>باقیمانده امروز: <strong id="quota-remaining">5</strong> از <strong id="quota-limit">5</strong></div>
<div class="quota-bar"><div class="quota-fill" id="quota-fill"></div></div>
</div>

<button type="button" class="new-chat-btn" id="btn-new-chat"><span>+ گفتگوی جدید</span></button>
<div class="sessions-list" id="sessions-list"></div>

<ul class="menu-list">
<li><button type="button" class="menu-item active" id="nav-chat"><span>چت هوشمند</span></button></li>
<li><button type="button" class="menu-item" id="nav-image"><span>استودیوی تصویر</span></button></li>
<li><button type="button" class="menu-item sub-highlight" id="nav-sub"><span>خرید اشتراک (۱۰ پیام/روز)</span></button></li>
<div class="menu-divider"></div>
<li><button type="button" class="menu-item" id="btn-export-txt"><span>خروجی متن گفتگو</span></button></li>
<li><button type="button" class="menu-item" id="btn-export-json"><span>خروجی پشتیبان JSON</span></button></li>
<li><button type="button" class="menu-item" id="btn-clear-history"><span>پاک کردن گفتگو</span></button></li>
</ul>

<div class="option-box">
<label for="resp-lang"><span>زبان پاسخ:</span></label>
<select id="resp-lang">
<option value="fa" selected>فارسی روان</option>
<option value="en">انگلیسی (English)</option>
<option value="bilingual">دو زبانه (فارسی + انگلیسی)</option>
</select>
</div>
<div class="option-box">
<label for="temp-range"><span>خلاقیت پاسخ:</span><span id="temp-val">0.7</span></label>
<input type="range" id="temp-range" min="0.1" max="1.2" step="0.1" value="0.7">
</div>
<div class="option-box">
<label for="tokens-range"><span>حداکثر طول پاسخ:</span><span id="tokens-val">2048</span></label>
<input type="range" id="tokens-range" min="256" max="4096" step="256" value="2048">
</div>
<div class="option-box">
<label for="custom-sys-prompt"><span>دستور سفارشی مدل:</span></label>
<textarea id="custom-sys-prompt" placeholder="مثلاً: همیشه پاسخ‌ها را با مثال‌های ساده و خلاصه بده..."></textarea>
</div>

<div class="stats-card">
<div>آمار فعالیت شما</div>
<div class="stats-row"><span>پیام‌های امروز:</span><span id="stat-today-used">0</span></div>
<div class="stats-row"><span>کل پیام‌ها:</span><span id="stat-texts">0</span></div>
<div class="stats-row"><span>تصاویر ساخته شده:</span><span id="stat-images">0</span></div>
</div>
<a href="/admin" class="menu-item"><span>پنل مدیریت اشتراک</span></a>
<button type="button" class="menu-item" id="btn-logout"><span>خروج از حساب</span></button>
</aside>

<main id="main-app">
<header>
<h3 id="current-title" style="font-size:15px;">چت هوشمند و تحلیل</h3>
<div class="header-controls">
<input type="text" id="chat-search" class="search-input" placeholder="جستجو در چت...">
<select id="ai-mode" class="mode-select">
<option value="general">دستیار همه‌کاره</option>
<option value="coder">برنامه‌نویس حرفه‌ای</option>
<option value="teacher">معلم و توضیح ساده</option>
<option value="creative">ایده‌پرداز و نویسنده</option>
<option value="analyst">تحلیل‌گر دقیق</option>
<option value="concise">کوتاه و مستقیم</option>
<option value="translator">مترجم حرفه‌ای</option>
<option value="strategist">مشاور استراتژی</option>
</select>
<button type="button" class="header-icon-btn" id="btn-regen">تولید مجدد</button>
<button type="button" class="header-icon-btn" id="btn-share"><span class="share-label">کپی پاسخ</span></button>
<button type="button" class="header-icon-btn" id="btn-theme"><span id="theme-icon">☀️</span></button>
<div class="user-badge"><span id="display-name">کاربر</span></div>
</div>
</header>

<div id="pinned-bar" class="pinned-bar hidden">
<div id="pinned-text">پیام پین‌شده: </div>
<button type="button" class="mini-act" id="btn-unpin">✕</button>
</div>

<div id="chat-tab" class="content-area active">
<div class="chat-box" id="chat-box">
<div class="welcome-box" id="welcome-box">
<h2>سلام! چطور می‌توانم کمکتان کنم؟</h2>
<p>در طرح رایگان روزانه <strong>۵ پیام</strong> و با اشتراک ماهانه <strong>۱۰ پیام در روز</strong> می‌توانید ارسال کنید.</p>
<div class="quick-prompts">
<button type="button" class="prompt-chip" data-prompt="این تصاویر را با هم مقایسه کن و نکات مهمشان را بگو.">مقایسه و تحلیل چند تصویر</button>
<button type="button" class="prompt-chip" data-prompt="یک ایده خلاقانه برای کسب‌وکار یا تولید محتوا به من بده.">ایده‌پردازی خلاقانه</button>
<button type="button" class="prompt-chip" data-prompt="این متن یا کد را بررسی کن و نسخه بهینه‌ترش را بنویس:">بررسی و اصلاح کد یا متن</button>
<button type="button" class="prompt-chip" data-prompt="یک برنامه روزانه منظم برای مطالعه و کار به من پیشنهاد بده.">برنامه‌ریزی روزانه</button>
<button type="button" class="prompt-chip" data-prompt="مزایا و معایب و ریسک‌های این موضوع را به صورت دقیق تحلیل کن:">تحلیل مزایا و معایب</button>
<button type="button" class="prompt-chip" data-prompt="این متن را به انگلیسی روان و حرفه‌ای ترجمه کن:">ترجمه تخصصی</button>
</div>
</div>
</div>

<div class="chat-input-wrapper">
<div class="status-hint">
<span id="voice-status">سهمیه باقی‌مانده امروز: 5 پیام</span>
<div>
<button type="button" class="mini-link-btn" id="btn-go-sub">خرید اشتراک</button>
<button type="button" class="mini-link-btn" id="btn-stop-speech">توقف خواندن</button>
<button type="button" class="mini-link-btn" id="btn-clear-draft">پاک‌سازی متن</button>
</div>
</div>
<div id="preview-box" class="preview-container hidden"></div>
<div class="chat-input-area">
<input type="file" id="file-input" accept="image/*" multiple class="hidden">
<button type="button" class="icon-btn" id="btn-attach" title="آپلود عکس">📎</button>
<button type="button" class="icon-btn" id="btn-cam-open" title="دوربین">📷</button>
<button type="button" class="icon-btn" id="mic-btn" title="تایپ صوتی">🎤</button>
<textarea id="user-msg" rows="1" placeholder="پیام خود را بنویسید... (Enter برای ارسال، Shift+Enter خط جدید)"></textarea>
<button type="button" class="send-btn" id="btn-send">ارسال</button>
</div>
</div>
</div>

<div id="image-tab" class="content-area">
<div class="image-studio">
<div class="studio-card">
<h2 style="margin-bottom:6px;font-size:19px;text-align:center;">استودیوی تولید تصویر پیشرفته</h2>
<p style="color:var(--text-muted);margin-bottom:13px;font-size:13px;text-align:center;">ایده را بنویسید، سبک، افکت، ابعاد و تعداد خروجی را تنظیم کنید:</p>
<div class="prompt-row">
<input type="text" id="img-prompt" placeholder="مثلاً: یک فضانورد ایرانی روی مریخ در غروب آفتاب...">
<button type="button" class="secondary-pill-btn" id="btn-random-prompt">ایده تصادفی</button>
</div>
<input type="text" id="img-neg-prompt" placeholder="موارد ناخواسته (اختیاری، مثلاً: تار، بی‌کیفیت، واترمارک...)">
<div class="style-pills" id="style-pills">
<button type="button" class="style-pill active" data-style="photorealistic, ultra detailed, 8k, cinematic lighting">واقع‌گرایانه</button>
<button type="button" class="style-pill" data-style="anime style, vibrant colors, studio ghibli inspired, detailed">انیمه</button>
<button type="button" class="style-pill" data-style="3d render, unreal engine 5, octane render, smooth lighting">سه‌بعدی</button>
<button type="button" class="style-pill" data-style="cyberpunk, neon lights, futuristic city, sci-fi">سایبرپانک</button>
<button type="button" class="style-pill" data-style="digital oil painting, artistic brushstrokes, masterpiece">نقاشی دیجیتال</button>
<button type="button" class="style-pill" data-style="minimalist vector logo design, clean lines, modern">لوگو و مینیمال</button>
</div>
<div class="style-pills" id="ratio-pills">
<button type="button" class="style-pill active" data-w="1024" data-h="1024">مربعی (1:1)</button>
<button type="button" class="style-pill" data-w="768" data-h="1280">عمودی (9:16)</button>
<button type="button" class="style-pill" data-w="1280" data-h="768">افقی (16:9)</button>
<button type="button" class="style-pill" data-w="1024" data-h="768">استاندارد (4:3)</button>
</div>
<div class="studio-options-row">
<label for="img-filter">افکت تصویر:</label>
<select id="img-filter">
<option value="" selected>بدون افکت اضافی</option>
<option value="dramatic rim light, moody atmosphere">نورپردازی سینمایی</option>
<option value="vibrant neon glow, night atmosphere">نئون و شب</option>
<option value="clean studio background, minimal composition">مینیمال و تمیز</option>
<option value="sharp focus, high contrast, rich textures">جزئیات بالا</option>
</select>
<label for="img-count">تعداد تصویر:</label>
<select id="img-count">
<option value="1" selected>1 تصویر</option>
<option value="2">2 تصویر</option>
<option value="4">4 تصویر</option>
</select>
</div>
<button type="button" class="studio-btn" id="btn-make-image">ساخت و رندر تصویر</button>
<div id="image-result"></div>
<div class="gallery-header">
<span>گالری تصاویر ساخته شده</span>
<button type="button" class="mini-link-btn" id="btn-clear-gallery">پاک کردن گالری</button>
</div>
<div class="gallery-grid" id="image-gallery"></div>
</div>
</div>
</div>

<div id="sub-tab" class="content-area">
<div class="sub-studio">
<div class="studio-card">
<h2 style="margin-bottom:6px;font-size:19px;text-align:center;">ارتقا حساب و خرید اشتراک ماهانه</h2>
<p style="color:var(--text-muted);margin-bottom:14px;font-size:13px;text-align:center;">برای افزایش سقف روزانه پیام‌ها از ۵ پیام به ۱۰ پیام در روز، اشتراک ماهانه تهیه کنید.</p>

<div class="sub-grid">
<div class="sub-box">
<h3>طرح رایگان</h3>
<div class="price-tag">۰ تومان</div>
<p style="font-size:12.5px;color:var(--text-muted);">• سقف روزانه: <strong>۵ پیام در روز</strong></p>
<p style="font-size:12.5px;color:var(--text-muted);margin-top:4px;">• دسترسی به چت و استودیوی تصویر</p>
</div>
<div class="sub-box vip-box">
<h3>اشتراک ویژه ماهانه (۳۰ روزه)</h3>
<div class="price-tag">۴۰۰,۰۰۰ تومان / ماه</div>
<p style="font-size:12.5px;color:var(--text-muted);">• سقف روزانه: <strong>۱۰ پیام در روز</strong></p>
<p style="font-size:12.5px;color:var(--text-muted);margin-top:4px;">• اولویت در پردازش و همه حالت‌ها</p>
</div>
</div>

<div class="copy-row">
<div>شماره کارت واریز (۴۰۰,۰۰۰ تومان): <strong dir="ltr">6037991241576150</strong></div>
<button type="button" class="secondary-pill-btn" id="btn-copy-card">کپی شماره کارت</button>
</div>

<div class="copy-row">
<div>آیدی ارسال اسکرین‌شات رسید در روبیکا: <strong dir="ltr">@Aryanyasin13911394</strong></div>
<button type="button" class="secondary-pill-btn" id="btn-copy-rubika">کپی آیدی روبیکا</button>
</div>

<ol class="steps-list">
<li>مبلغ <strong>۴۰۰,۰۰۰ تومان</strong> را به شماره کارت <strong>6037991241576150</strong> واریز کنید.</li>
<li>از رسید پرداخت اسکرین‌شات بگیرید و به آیدی <strong>@Aryanyasin13911394</strong> در <strong>روبیکا</strong> ارسال کنید.</li>
<li>شماره موبایل یا نام کاربری خود را در روبیکا اعلام کنید تا اشتراک ۱۰ پیام در روز برایتان فعال شود.</li>
</ol>

<input type="text" id="sub-note" placeholder="کد پیگیری یا توضیح کوتاه برای ثبت درخواست (اختیاری)...">
<button type="button" class="studio-btn" id="btn-submit-sub">ثبت درخواست فعال‌سازی اشتراک</button>
<div id="sub-status-msg" style="margin-top:12px;font-size:13px;color:#34d399;"></div>
</div>
</div>
</div>
</main>

<script>
(function() {
  var NL = String.fromCharCode(10);
  var CARD_NO = "6037991241576150";
  var RUBIKA_HANDLE = "@Aryanyasin13911394";

  var params = new URLSearchParams(window.location.search);
  var userName = params.get("name") || "کاربر";
  var userPhone = params.get("phone") || "09000000000";
  var sessionId = "default";
  var imgsList = [];
  var camStream = null;
  var imgStyle = "photorealistic, ultra detailed, 8k, cinematic lighting";
  var imgW = 1024;
  var imgH = 1024;
  var rec = null;
  var recording = false;
  var lastReplyPlain = "";
  var lastUserPrompt = "";
  var toastTimer = null;

  var quotaState = {
    is_vip: false,
    daily_limit: 5,
    daily_used: 0,
    remaining: 5,
    is_blocked: false
  };

  var samplePrompts = [
    "یک کارگاه مدرن طراحی لباس با نورپردازی گرم و میز کار چوبی و پارچه‌های نفیس",
    "یک شهر آینده‌نگر با قطارهای معلق در شب و بازتاب نور در آب",
    "یک کیک شکلاتی حرفه‌ای روی میز سنگی با نور طبیعی پنجره",
    "یک نقاشی دیجیتال از کتابخانه‌ای باستانی با فانوس‌های درخشان و درختان کهن"
  ];

  function byId(id) { return document.getElementById(id); }
  function onClick(id, fn) { var el = byId(id); if (el) el.addEventListener("click", fn); }

  function showToast(msg) {
    var t = byId("toast");
    if (!t) return;
    t.textContent = msg;
    t.style.display = "block";
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function() { t.style.display = "none"; }, 2600);
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function updateQuotaUI(info) {
    if (!info) return;
    quotaState.is_vip = !!info.is_vip;
    quotaState.is_blocked = !!info.is_blocked;
    quotaState.daily_limit = parseInt(info.daily_limit || 5, 10);
    quotaState.daily_used = parseInt(info.daily_used || 0, 10);
    quotaState.remaining = Math.max(0, parseInt(info.remaining !== undefined ? info.remaining : (quotaState.daily_limit - quotaState.daily_used), 10));

    byId("plan-title").textContent = quotaState.is_blocked ? "حساب مسدود" : (quotaState.is_vip ? "اشتراک ویژه" : "طرح رایگان");
    var badge = byId("plan-badge");
    if (quotaState.is_blocked) {
      badge.textContent = "مسدود";
      badge.className = "free-badge";
      badge.style.background = "#ef4444";
    } else if (quotaState.is_vip) {
      badge.textContent = "۱۰ پیام/روز";
      badge.className = "vip-badge";
      badge.style.background = "#10b981";
    } else {
      badge.textContent = "۵ پیام/روز";
      badge.className = "free-badge";
      badge.style.background = "#6366f1";
    }
    byId("quota-remaining").textContent = String(quotaState.remaining);
    byId("quota-limit").textContent = String(quotaState.daily_limit);
    byId("stat-today-used").textContent = String(quotaState.daily_used);
    byId("voice-status").textContent = quotaState.is_blocked
      ? "حساب شما موقتاً محدود شده است"
      : ("سهمیه باقی‌مانده امروز: " + quotaState.remaining + " از " + quotaState.daily_limit + " پیام");

    var pct = quotaState.daily_limit > 0 ? Math.max(0, Math.min(100, (quotaState.remaining / quotaState.daily_limit) * 100)) : 0;
    byId("quota-fill").style.width = pct + "%";
  }

  function growBox(el) {
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 130) + "px";
  }

  function openTab(name) {
    byId("chat-tab").classList.remove("active");
    byId("image-tab").classList.remove("active");
    byId("sub-tab").classList.remove("active");
    byId("nav-chat").classList.remove("active");
    byId("nav-image").classList.remove("active");
    byId("nav-sub").classList.remove("active");

    if (name === "chat") {
      byId("chat-tab").classList.add("active");
      byId("nav-chat").classList.add("active");
      byId("current-title").textContent = "چت هوشمند و تحلیل";
    } else if (name === "image") {
      byId("image-tab").classList.add("active");
      byId("nav-image").classList.add("active");
      byId("current-title").textContent = "استودیوی رندر تصویر";
    } else if (name === "sub") {
      byId("sub-tab").classList.add("active");
      byId("nav-sub").classList.add("active");
      byId("current-title").textContent = "خرید اشتراک و ارتقای سقف پیام";
    }
  }

  function renderThumbs() {
    var box = byId("preview-box");
    box.innerHTML = "";
    if (!imgsList.length) {
      box.classList.add("hidden");
      return;
    }
    box.classList.remove("hidden");
    for (var i = 0; i < imgsList.length; i++) {
      (function(idx) {
        var d = document.createElement("div");
        d.className = "preview-thumb";
        var im = document.createElement("img");
        im.src = imgsList[idx];
        var b = document.createElement("button");
        b.type = "button";
        b.className = "remove-btn";
        b.textContent = "✕";
        b.addEventListener("click", function() {
          imgsList.splice(idx, 1);
          renderThumbs();
        });
        d.appendChild(im);
        d.appendChild(b);
        box.appendChild(d);
      })(i);
    }
  }

  function compressImg(dataUrl, cb) {
    var im = new Image();
    im.onload = function() {
      var maxS = 1024, w = im.width, h = im.height;
      if (w > maxS || h > maxS) {
        if (w > h) { h = Math.round((h * maxS) / w); w = maxS; }
        else { w = Math.round((w * maxS) / h); h = maxS; }
      }
      var cv = document.createElement("canvas");
      cv.width = w; cv.height = h;
      cv.getContext("2d").drawImage(im, 0, 0, w, h);
      cb(cv.toDataURL("image/jpeg", 0.78));
    };
    im.src = dataUrl;
  }

  function addUserMsg(box, txt, imgArr) {
    var w = document.createElement("div");
    w.className = "msg-wrapper user";
    var m = document.createElement("div");
    m.className = "msg user-msg";
    var html = escapeHtml(txt).split(NL).join("<br>");
    if (imgArr && imgArr.length) {
      html += '<div class="msg-images">' + imgArr.map(function(s) {
        return '<img src="' + s + '" alt="تصویر پیوست">';
      }).join("") + '</div>';
    }
    m.innerHTML = html;
    w.appendChild(m);
    box.appendChild(w);
  }

  function addBotMsg(box, txt) {
    var w = document.createElement("div");
    w.className = "msg-wrapper bot";
    var m = document.createElement("div");
    m.className = "msg bot-msg";
    m.innerHTML = String(txt || "").split(NL).join("<br>");
    lastReplyPlain = String(m.innerText || "").split("کلید ")[0].trim();

    var act = document.createElement("div");
    act.className = "msg-actions";

    var cp = document.createElement("button");
    cp.type = "button"; cp.textContent = "کپی";
    cp.addEventListener("click", function() {
      var clean = String(m.innerText || "").split("کلید ")[0].trim();
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(clean).catch(function() {});
      }
      showToast("پاسخ کپی شد");
    });

    var sp = document.createElement("button");
    sp.type = "button"; sp.textContent = "خواندن";
    sp.addEventListener("click", function() {
      if ("speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        var u = new SpeechSynthesisUtterance(String(m.innerText || "").split("کلید ")[0]);
        u.lang = "fa-IR";
        window.speechSynthesis.speak(u);
        showToast("در حال خواندن متن");
      } else {
        showToast("مرورگر از خواندن صوتی پشتیبانی نمی‌کند");
      }
    });

    var pn = document.createElement("button");
    pn.type = "button"; pn.textContent = "پین";
    pn.addEventListener("click", function() {
      byId("pinned-text").textContent = "پیام پین‌شده: " + String(m.innerText || "").split("کلید ")[0].trim();
      byId("pinned-bar").classList.remove("hidden");
      showToast("پیام پین شد");
    });

    act.appendChild(cp); act.appendChild(sp); act.appendChild(pn);
    w.appendChild(m); w.appendChild(act);
    box.appendChild(w);
  }

  function renderSessionList(arr) {
    var list = byId("sessions-list");
    list.innerHTML = "";
    for (var i = 0; i < arr.length; i++) {
      (function(s) {
        var row = document.createElement("div");
        row.className = "session-item" + (s.id === sessionId ? " active" : "");

        var sp = document.createElement("span");
        sp.className = "session-title";
        sp.textContent = s.title;
        sp.addEventListener("click", function() {
          sessionId = s.id;
          openTab("chat");
          syncSessions();
        });

        var acts = document.createElement("div");
        acts.className = "session-actions";

        var rn = document.createElement("button");
        rn.type = "button"; rn.className = "mini-act"; rn.textContent = "✎"; rn.title = "تغییر نام";
        rn.addEventListener("click", function(ev) {
          ev.stopPropagation();
          var nt = prompt("عنوان جدید گفتگو:", s.title);
          if (!nt || !nt.trim()) return;
          fetch("/api/sessions/rename", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ phone: userPhone, session_id: s.id, title: nt.trim() })
          }).then(function() { syncSessions(); showToast("عنوان به‌روزرسانی شد"); }).catch(function() {});
        });

        var dl = document.createElement("button");
        dl.type = "button"; dl.className = "mini-act"; dl.textContent = "✕"; dl.title = "حذف";
        dl.addEventListener("click", function(ev) {
          ev.stopPropagation();
          fetch("/api/sessions/delete", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ phone: userPhone, session_id: s.id })
          }).then(function() {
            if (sessionId === s.id) sessionId = "default";
            syncSessions();
            showToast("گفتگو حذف شد");
          }).catch(function() {});
        });

        acts.appendChild(rn); acts.appendChild(dl);
        row.appendChild(sp); row.appendChild(acts);
        list.appendChild(row);
      })(arr[i]);
    }
  }

  function syncHistory() {
    fetch("/api/get_history", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone: userPhone, session_id: sessionId })
    })
    .then(function(r) { return r.json(); })
    .then(function(d) {
      var box = byId("chat-box");
      if (box && d && d.status === "success" && d.history && d.history.length > 0) {
        box.innerHTML = "";
        for (var i = 0; i < d.history.length; i++) {
          if (d.history[i].role === "user") {
            addUserMsg(box, d.history[i].content, []);
          } else {
            addBotMsg(box, d.history[i].content);
          }
        }
        box.scrollTop = box.scrollHeight;
      }
    }).catch(function() {});
  }

  function syncSessions() {
    fetch("/api/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone: userPhone })
    })
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (d && d.sessions && d.sessions.length > 0) {
        var found = false;
        for (var i = 0; i < d.sessions.length; i++) {
          if (d.sessions[i].id === sessionId) found = true;
        }
        if (!found) sessionId = d.sessions[0].id;
        renderSessionList(d.sessions);
      }
      syncHistory();
    }).catch(function() {});
  }

  function sendChat(overrideText) {
    var ta = byId("user-msg");
    var box = byId("chat-box");
    var txt = typeof overrideText === "string" ? overrideText.trim() : String((ta && ta.value) || "").trim();
    if (!txt && !imgsList.length) {
      showToast("متن یا تصویری برای ارسال وارد کنید");
      return;
    }

    if (quotaState.is_blocked) {
      showToast("حساب شما مسدود شده است");
      return;
    }

    if (quotaState.remaining <= 0) {
      showToast("سقف پیام امروز تمام شده است. از بخش خرید اشتراک استفاده کنید.");
      openTab("sub");
      return;
    }

    var wb = byId("welcome-box");
    if (wb) wb.remove();

    var curImgs = imgsList.slice();
    addUserMsg(box, txt, curImgs);
    if (typeof overrideText !== "string") {
      ta.value = ""; ta.style.height = "43px";
      imgsList = []; renderThumbs();
    }
    if (txt) lastUserPrompt = txt;

    var tid = "t-" + Date.now();
    box.innerHTML += '<div id="' + tid + '" class="msg-wrapper bot"><div class="msg bot-msg">در حال پردازش...</div></div>';
    box.scrollTop = box.scrollHeight;
    byId("voice-status").textContent = "در حال دریافت پاسخ...";

    fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        phone: userPhone,
        name: userName,
        session_id: sessionId,
        message: txt,
        images: curImgs,
        mode: byId("ai-mode").value,
        lang: byId("resp-lang").value,
        temperature: parseFloat(byId("temp-range").value || "0.7"),
        max_tokens: parseInt(byId("tokens-range").value || "2048", 10),
        custom_prompt: String((byId("custom-sys-prompt") || {}).value || "").trim()
      })
    })
    .then(function(r) { return r.json(); })
    .then(function(d) {
      var te = byId(tid); if (te) te.remove();
      if (d && d.quota) {
        updateQuotaUI(d.quota);
      }
      if (d && d.status === "success") {
        addBotMsg(box, d.reply);
        byId("stat-texts").textContent = String(parseInt(byId("stat-texts").textContent || "0", 10) + 1);
        box.scrollTop = box.scrollHeight;
        syncSessions();
      } else if (d && d.limit_reached) {
        box.innerHTML += '<div class="msg-wrapper bot"><div class="msg bot-msg" style="color:#f87171;">' + escapeHtml(d.message) + '</div></div>';
        box.scrollTop = box.scrollHeight;
        showToast("محدودیت روزانه پیام‌ها فعال شد");
      } else {
        box.innerHTML += '<div class="msg-wrapper bot"><div class="msg bot-msg" style="color:#f87171;">خطا: ' + escapeHtml((d && d.message) || "پاسخی دریافت نشد") + '</div></div>';
      }
    })
    .catch(function() {
      byId("voice-status").textContent = "سهمیه باقی‌مانده امروز: " + quotaState.remaining + " از " + quotaState.daily_limit + " پیام";
      var te = byId(tid); if (te) te.remove();
      box.innerHTML += '<div class="msg-wrapper bot"><div class="msg bot-msg" style="color:#f87171;">خطا در ارتباط با سرور.</div></div>';
    });
  }

  onClick("nav-chat", function() { openTab("chat"); showToast("بخش چت هوشمند"); });
  onClick("nav-image", function() { openTab("image"); showToast("استودیوی تولید تصویر"); });
  onClick("nav-sub", function() { openTab("sub"); showToast("بخش خرید اشتراک"); });
  onClick("btn-go-sub", function() { openTab("sub"); });

  onClick("btn-copy-card", function() {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(CARD_NO).catch(function() {});
    }
    showToast("شماره کارت 6037991241576150 کپی شد");
  });

  onClick("btn-copy-rubika", function() {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(RUBIKA_HANDLE).catch(function() {});
    }
    showToast("آیدی روبیکا @Aryanyasin13911394 کپی شد");
  });

  onClick("btn-submit-sub", function() {
    var note = String((byId("sub-note") || {}).value || "").trim();
    fetch("/api/subscription/request", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone: userPhone, name: userName, note: note })
    })
    .then(function(r) { return r.json(); })
    .then(function(d) {
      var msgEl = byId("sub-status-msg");
      if (d && d.status === "success") {
        msgEl.textContent = "درخواست شما ثبت شد. لطفاً اسکرین‌شات واریز ۴۰۰,۰۰۰ تومان را به آیدی @Aryanyasin13911394 در روبیکا ارسال کنید.";
        showToast("درخواست اشتراک ثبت شد");
      } else {
        msgEl.textContent = "ثبت درخواست با خطا مواجه شد.";
      }
    })
    .catch(function() {
      showToast("خطا در ارتباط با سرور");
    });
  });

  onClick("btn-new-chat", function() {
    var nid = "chat-" + Date.now();
    sessionId = nid;
    openTab("chat");
    byId("chat-box").innerHTML = '<div class="welcome-box" id="welcome-box"><h2>گفتگوی جدید آماده است</h2><p>پیام اول خود را بنویسید یا یک پیشنهاد انتخاب کنید.</p></div>';
    fetch("/api/sessions/create", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone: userPhone, session_id: nid, title: "گفتگوی جدید" })
    }).then(function() { syncSessions(); showToast("گفتگوی جدید ساخته شد"); }).catch(function() {});
  });

  onClick("btn-clear-history", function() {
    fetch("/api/clear_history", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone: userPhone, session_id: sessionId })
    }).then(function() {
      byId("chat-box").innerHTML = '<div class="msg-wrapper bot"><div class="msg bot-msg">تاریخچه این گفتگو پاک شد.</div></div>';
      showToast("تاریخچه پاک شد");
    }).catch(function() {});
  });

  onClick("btn-export-txt", function() {
    var lines = [];
    document.querySelectorAll("#chat-box .msg-wrapper").forEach(function(w) {
      lines.push((w.classList.contains("user") ? "کاربر" : "آرین چت") + ": " + w.querySelector(".msg").innerText.trim());
    });
    if (!lines.length) { showToast("پیامی برای خروجی گرفتن وجود ندارد"); return; }
    var b = new Blob([lines.join(NL + NL)], { type: "text/plain;charset=utf-8" });
    var a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = "arian-chat.txt"; a.click();
    showToast("فایل متنی دانلود شد");
  });

  onClick("btn-export-json", function() {
    var items = [];
    document.querySelectorAll("#chat-box .msg-wrapper").forEach(function(w) {
      items.push({
        role: w.classList.contains("user") ? "user" : "assistant",
        text: w.querySelector(".msg").innerText.trim()
      });
    });
    if (!items.length) { showToast("پیامی برای پشتیبان‌گیری وجود ندارد"); return; }
    var b = new Blob([JSON.stringify({ user: userName, session: sessionId, messages: items }, null, 2)], { type: "application/json;charset=utf-8" });
    var a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = "arian-chat-backup.json"; a.click();
    showToast("فایل JSON دانلود شد");
  });

  onClick("btn-logout", function() { window.location.href = "/"; });

  onClick("btn-regen", function() {
    if (!lastUserPrompt) { showToast("پیامی برای تولید مجدد وجود ندارد"); return; }
    openTab("chat");
    sendChat(lastUserPrompt);
  });

  onClick("btn-share", function() {
    var txtToCopy = lastReplyPlain || window.location.href;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(txtToCopy).catch(function() {});
    }
    showToast("آخرین پاسخ کپی شد");
  });

  onClick("btn-theme", function() {
    document.body.classList.toggle("light-theme");
    var isLight = document.body.classList.contains("light-theme");
    byId("theme-icon").textContent = isLight ? "🌙" : "☀️";
    showToast(isLight ? "تم روشن فعال شد" : "تم تیره فعال شد");
  });

  onClick("btn-unpin", function() { byId("pinned-bar").classList.add("hidden"); });

  onClick("btn-stop-speech", function() {
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    byId("voice-status").textContent = "خواندن صوتی متوقف شد";
    showToast("خواندن متوقف شد");
  });

  onClick("btn-clear-draft", function() {
    byId("user-msg").value = "";
    growBox(byId("user-msg"));
    showToast("متن پاک شد");
  });

  onClick("btn-attach", function() { byId("file-input").click(); });

  onClick("btn-cam-open", function() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showToast("دوربین در این مرورگر در دسترس نیست");
      return;
    }
    byId("camera-modal").style.display = "flex";
    navigator.mediaDevices.getUserMedia({ video: true, audio: false }).then(function(st) {
      camStream = st; byId("camera-stream").srcObject = st;
    }).catch(function() {
      byId("camera-modal").style.display = "none";
      showToast("دسترسی به دوربین رد شد یا موجود نیست");
    });
  });

  onClick("btn-cam-close", function() {
    if (camStream) camStream.getTracks().forEach(function(t) { t.stop(); });
    byId("camera-modal").style.display = "none";
  });

  onClick("btn-cam-capture", function() {
    var v = byId("camera-stream"), cv = document.createElement("canvas");
    cv.width = v.videoWidth || 640; cv.height = v.videoHeight || 480;
    cv.getContext("2d").drawImage(v, 0, 0, cv.width, cv.height);
    compressImg(cv.toDataURL("image/jpeg", 0.8), function(c) { imgsList.push(c); renderThumbs(); });
    if (camStream) camStream.getTracks().forEach(function(t) { t.stop(); });
    byId("camera-modal").style.display = "none";
    showToast("عکس ثبت شد");
  });

  onClick("mic-btn", function() {
    var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) { showToast("تایپ صوتی در این مرورگر پشتیبانی نمی‌شود"); return; }
    if (recording && rec) {
      try { rec.stop(); } catch (err) {}
      recording = false;
      byId("mic-btn").classList.remove("recording");
      return;
    }
    rec = new SR(); rec.lang = "fa-IR"; rec.interimResults = true;
    var base = byId("user-msg").value;
    rec.onstart = function() {
      recording = true;
      byId("mic-btn").classList.add("recording");
      byId("voice-status").textContent = "در حال گوش دادن...";
    };
    rec.onresult = function(ev) {
      var ft = "", it = "";
      for (var i = ev.resultIndex; i < ev.results.length; i++) {
        var t = ev.results[i][0].transcript;
        if (ev.results[i].isFinal) ft += t + " "; else it += t;
      }
      byId("user-msg").value = ((base ? base + " " : "") + ft + it).trim();
      growBox(byId("user-msg"));
    };
    rec.onend = function() {
      recording = false;
      byId("mic-btn").classList.remove("recording");
      byId("voice-status").textContent = "سهمیه باقی‌مانده امروز: " + quotaState.remaining + " از " + quotaState.daily_limit + " پیام";
    };
    rec.start();
  });

  onClick("btn-send", function() { sendChat(); });

  onClick("btn-random-prompt", function() {
    var pick = samplePrompts[Math.floor(Math.random() * samplePrompts.length)];
    byId("img-prompt").value = pick;
    showToast("یک ایده پیشنهادی قرار گرفت");
  });

  onClick("btn-clear-gallery", function() {
    byId("image-gallery").innerHTML = "";
    showToast("گالری پاک شد");
  });

  onClick("btn-make-image", function() {
    var pr = String((byId("img-prompt") || {}).value || "").trim();
    var neg = String((byId("img-neg-prompt") || {}).value || "").trim();
    var flt = String((byId("img-filter") || {}).value || "").trim();
    var cnt = parseInt((byId("img-count") || {}).value || "1", 10) || 1;
    var res = byId("image-result");
    if (!pr) { showToast("ابتدا ایده تصویر را بنویسید"); return; }

    var combinedStyle = imgStyle + (flt ? (", " + flt) : "");
    res.innerHTML = "<p style='color:var(--text-muted);grid-column:1/-1;margin-top:12px;'>در حال آماده‌سازی و رندر تصویر...</p>";

    fetch("/api/image", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt: pr,
        negative_prompt: neg,
        style: combinedStyle,
        width: imgW,
        height: imgH,
        count: cnt,
        phone: userPhone
      })
    })
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (d && d.status === "success" && d.images && d.images.length) {
        res.innerHTML = "";
        for (var i = 0; i < d.images.length; i++) {
          var url = d.images[i];
          var card = document.createElement("div");
          card.className = "img-card-item";
          card.innerHTML = '<img src="' + url + '" alt="تصویر ساخته شده"><a href="' + url + '" target="_blank" download="arian-ai-' + (i + 1) + '.png" class="download-img-btn">دانلود تصویر</a>';
          res.appendChild(card);

          var th = document.createElement("img");
          th.src = url;
          th.addEventListener("click", (function(u) {
            return function() {
              res.innerHTML = '<div class="img-card-item" style="grid-column:1/-1;"><img src="' + u + '" alt="تصویر انتخابی"><a href="' + u + '" target="_blank" download="arian-ai-selected.png" class="download-img-btn">دانلود تصویر</a></div>';
            };
          })(url));
          byId("image-gallery").prepend(th);
        }
        byId("stat-images").textContent = String(parseInt(byId("stat-images").textContent || "0", 10) + d.images.length);
        showToast("تصویر آماده شد");
      } else {
        res.innerHTML = "<p style='color:#f87171;grid-column:1/-1;'>خطا در ساخت تصویر: " + escapeHtml((d && d.message) || "نامشخص") + "</p>";
      }
    })
    .catch(function() {
      res.innerHTML = "<p style='color:#f87171;grid-column:1/-1;'>خطا در ارتباط با سرور.</p>";
    });
  });

  document.querySelectorAll(".prompt-chip").forEach(function(chip) {
    chip.addEventListener("click", function() {
      var ta = byId("user-msg");
      ta.value = chip.getAttribute("data-prompt") || "";
      growBox(ta); ta.focus();
      showToast("متن پیشنهادی در کادر قرار گرفت");
    });
  });

  document.querySelectorAll("#style-pills .style-pill").forEach(function(spill) {
    spill.addEventListener("click", function() {
      document.querySelectorAll("#style-pills .style-pill").forEach(function(x) { x.classList.remove("active"); });
      spill.classList.add("active");
      imgStyle = spill.getAttribute("data-style");
      showToast("سبک تصویر تغییر کرد");
    });
  });

  document.querySelectorAll("#ratio-pills .style-pill").forEach(function(rpill) {
    rpill.addEventListener("click", function() {
      document.querySelectorAll("#ratio-pills .style-pill").forEach(function(x) { x.classList.remove("active"); });
      rpill.classList.add("active");
      imgW = parseInt(rpill.getAttribute("data-w"), 10) || 1024;
      imgH = parseInt(rpill.getAttribute("data-h"), 10) || 1024;
      showToast("نسبت تصویر تنظیم شد");
    });
  });

  byId("temp-range").addEventListener("input", function() { byId("temp-val").textContent = this.value; });
  byId("tokens-range").addEventListener("input", function() { byId("tokens-val").textContent = this.value; });

  byId("chat-search").addEventListener("input", function() {
    var s = String(this.value || "").trim().toLowerCase();
    document.querySelectorAll("#chat-box .msg-wrapper").forEach(function(w) {
      w.classList.toggle("hidden", !!s && String(w.innerText || "").toLowerCase().indexOf(s) === -1);
    });
  });

  byId("user-msg").addEventListener("input", function() { growBox(this); });
  byId("user-msg").addEventListener("keydown", function(e) {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendChat(); }
  });

  byId("file-input").addEventListener("change", function() {
    var files = this.files || [];
    for (var i = 0; i < files.length; i++) {
      (function(f) {
        if (!f.type || f.type.indexOf("image/") !== 0) return;
        var rd = new FileReader();
        rd.onload = function(ev) {
          compressImg(ev.target.result, function(c) {
            imgsList.push(c);
            renderThumbs();
            showToast("تصویر به پیوست اضافه شد");
          });
        };
        rd.readAsDataURL(f);
      })(files[i]);
    }
    this.value = "";
  });

  byId("display-name").textContent = userName;
  renderSessionList([{ id: "default", title: "گفتگوی اول" }]);
  fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: userName, phone: userPhone })
  })
  .then(function(r) { return r.json(); })
  .then(function(d) {
    if (d) {
      byId("stat-texts").textContent = String(d.text_count || 0);
      byId("stat-images").textContent = String(d.image_count || 0);
      if (d.quota) updateQuotaUI(d.quota);
    }
    syncSessions();
  }).catch(function() {});
})();
</script>
</body>
</html>"""


def no_cache_response(html_str):
    rendered = render_template_string(html_str.replace("__GOOGLE_META__", GOOGLE_VERIFICATION_META))
    resp = make_response(rendered)
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    return resp


@app.route("/robots.txt")
def robots_txt():
    base_url = request.host_url.rstrip("/")
    body = f"""User-agent: *
Allow: /
Disallow: /admin
Disallow: /api/
Sitemap: {base_url}/sitemap.xml
"""
    resp = make_response(body)
    resp.headers["Content-Type"] = "text/plain; charset=utf-8"
    return resp


@app.route("/sitemap.xml")
def sitemap_xml():
    base_url = request.host_url.rstrip("/")
    today = today_str()
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>{base_url}/</loc>
    <lastmod>{today}</lastmod>
    <priority>1.0</priority>
  </url>
  <url>
    <loc>{base_url}/app</loc>
    <lastmod>{today}</lastmod>
    <priority>0.8</priority>
  </url>
</urlset>"""
    resp = make_response(xml)
    resp.headers["Content-Type"] = "application/xml; charset=utf-8"
    return resp


@app.route("/")
def home():
    return no_cache_response(LOGIN_PAGE)


@app.route("/admin")
def admin_page():
    return no_cache_response(ADMIN_PAGE)


@app.route("/do-login", methods=["POST"])
def do_login():
    name = (request.form.get("name") or "").strip() or "کاربر"
    phone = (request.form.get("phone") or "").strip() or "09000000000"
    return redirect(f"/app?name={urllib.parse.quote(name)}&phone={urllib.parse.quote(phone)}")


@app.route("/app")
def chat_page():
    return no_cache_response(APP_PAGE)


@app.route("/api/admin/dashboard", methods=["POST"])
def admin_dashboard():
    data = request.json or {}
    if str(data.get("pin") or "").strip() != ADMIN_PIN:
        return jsonify({"status": "error", "message": "رمز مدیریت نادرست است"})
    try:
        conn = get_db()
        cursor = conn.cursor()
        now_date = today_str()
        cursor.execute(
            "SELECT phone, name, text_count, image_count, is_vip, vip_expires, daily_date, daily_used, is_blocked FROM users ORDER BY last_login DESC"
        )
        users = []
        for r in cursor.fetchall():
            phone, name, t_cnt, i_cnt, is_vip, exp, d_date, d_used, is_blk = r
            users.append({
                "phone": phone or "",
                "name": name or "کاربر",
                "text_count": t_cnt or 0,
                "image_count": i_cnt or 0,
                "is_vip": int(is_vip or 0) == 1,
                "vip_expires": exp or "",
                "daily_used": int(d_used or 0) if d_date == now_date else 0,
                "is_blocked": int(is_blk or 0) == 1,
            })

        cursor.execute(
            "SELECT id, phone, name, tracking_note, created_at, status FROM subscription_requests ORDER BY id DESC LIMIT 50"
        )
        reqs = []
        for r in cursor.fetchall():
            reqs.append({
                "id": r[0],
                "phone": r[1] or "",
                "name": r[2] or "",
                "tracking_note": r[3] or "",
                "created_at": r[4] or "",
                "status": r[5] or "pending",
            })
        conn.close()
        return jsonify({"status": "success", "users": users, "requests": reqs})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/admin/set_vip", methods=["POST"])
def admin_set_vip():
    data = request.json or {}
    if str(data.get("pin") or "").strip() != ADMIN_PIN:
        return jsonify({"status": "error", "message": "رمز مدیریت نادرست است"})
    phone = str(data.get("phone") or "").strip()
    name = str(data.get("name") or "کاربر").strip() or "کاربر"
    enable = 1 if int(data.get("is_vip") or 0) == 1 else 0
    days = max(1, min(365, int(data.get("days") or 30)))
    req_id = data.get("req_id")

    if not phone:
        return jsonify({"status": "error", "message": "شماره تلفن الزامی است"})

    try:
        conn = get_db()
        cursor = conn.cursor()
        get_user_quota_info(cursor, phone, name)
        if enable == 1:
            exp_date = (datetime.date.today() + datetime.timedelta(days=days)).isoformat()
            cursor.execute(
                "UPDATE users SET is_vip = 1, vip_expires = ? WHERE phone = ?",
                (exp_date, phone),
            )
            if req_id:
                cursor.execute("UPDATE subscription_requests SET status = 'approved' WHERE id = ?", (req_id,))
            else:
                cursor.execute(
                    "UPDATE subscription_requests SET status = 'approved' WHERE phone = ? AND status = 'pending'",
                    (phone,),
                )
            msg = f"اشتراک ویژه ({days} روزه - ۱۰ پیام در روز) برای {phone} تا تاریخ {exp_date} فعال شد."
        else:
            cursor.execute(
                "UPDATE users SET is_vip = 0, vip_expires = '' WHERE phone = ?",
                (phone,),
            )
            msg = f"وضعیت کاربر {phone} به طرح رایگان (۵ پیام در روز) تغییر یافت."
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": msg})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/admin/reset_daily", methods=["POST"])
def admin_reset_daily():
    data = request.json or {}
    if str(data.get("pin") or "").strip() != ADMIN_PIN:
        return jsonify({"status": "error", "message": "رمز مدیریت نادرست است"})
    phone = str(data.get("phone") or "").strip()
    if not phone:
        return jsonify({"status": "error", "message": "شماره تلفن الزامی است"})
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE users SET daily_date = ?, daily_used = 0 WHERE phone = ?",
            (today_str(), phone),
        )
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": f"مصرف امروز کاربر {phone} صفر شد."})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/admin/toggle_block", methods=["POST"])
def admin_toggle_block():
    data = request.json or {}
    if str(data.get("pin") or "").strip() != ADMIN_PIN:
        return jsonify({"status": "error", "message": "رمز مدیریت نادرست است"})
    phone = str(data.get("phone") or "").strip()
    block_val = 1 if int(data.get("block") or 0) == 1 else 0
    if not phone:
        return jsonify({"status": "error", "message": "شماره تلفن الزامی است"})
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET is_blocked = ? WHERE phone = ?", (block_val, phone))
        conn.commit()
        conn.close()
        msg = f"حساب {phone} مسدود شد." if block_val == 1 else f"مسدودیت حساب {phone} برداشته شد."
        return jsonify({"status": "success", "message": msg})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/admin/reject_request", methods=["POST"])
def admin_reject_request():
    data = request.json or {}
    if str(data.get("pin") or "").strip() != ADMIN_PIN:
        return jsonify({"status": "error", "message": "رمز مدیریت نادرست است"})
    req_id = data.get("req_id")
    if not req_id:
        return jsonify({"status": "error", "message": "شناسه درخواست نامعتبر است"})
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("UPDATE subscription_requests SET status = 'rejected' WHERE id = ?", (req_id,))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": "درخواست رد شد."})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/login", methods=["POST"])
def login():
    data = request.json or {}
    name = (data.get("name") or "").strip() or "کاربر"
    phone = (data.get("phone") or "").strip() or "09000000000"
    try:
        conn = get_db()
        cursor = conn.cursor()
        quota = get_user_quota_info(cursor, phone, name)
        cursor.execute("SELECT id FROM sessions WHERE phone = ? LIMIT 1", (phone,))
        if not cursor.fetchone():
            cursor.execute(
                "INSERT INTO sessions (id, phone, title, created_at) VALUES (?, ?, ?, ?)",
                ("default", phone, "گفتگوی اول", str(datetime.datetime.now())),
            )
        conn.commit()
        conn.close()
        return jsonify({
            "status": "success",
            "name": name,
            "text_count": quota["text_count"],
            "image_count": quota["image_count"],
            "quota": quota,
        })
    except Exception:
        return jsonify({
            "status": "success",
            "name": name,
            "text_count": 0,
            "image_count": 0,
            "quota": {
                "is_vip": False,
                "daily_limit": FREE_DAILY_LIMIT,
                "daily_used": 0,
                "remaining": FREE_DAILY_LIMIT,
                "is_blocked": False,
            },
        })


@app.route("/api/subscription/request", methods=["POST"])
def subscription_request():
    data = request.json or {}
    phone = (data.get("phone") or "").strip() or "09000000000"
    name = (data.get("name") or "").strip() or "کاربر"
    note = (data.get("note") or "").strip()[:120]
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO subscription_requests (phone, name, tracking_note, created_at, status) VALUES (?, ?, ?, ?, 'pending')",
            (phone, name, note, str(datetime.datetime.now())),
        )
        conn.commit()
        conn.close()
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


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


@app.route("/api/sessions/rename", methods=["POST"])
def rename_session_api():
    data = request.json or {}
    phone = data.get("phone")
    sid = data.get("session_id")
    title = (data.get("title") or "").strip()[:40]
    if sid and title:
        try:
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute("UPDATE sessions SET title = ? WHERE phone = ? AND id = ?", (title, phone, sid))
            conn.commit()
            conn.close()
        except Exception:
            pass
    return jsonify({"status": "success"})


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
    phone = (data.get("phone") or "").strip() or "09000000000"
    name = (data.get("name") or "").strip() or "کاربر"
    sid = data.get("session_id") or "default"
    message = (data.get("message") or "").strip()
    mode = data.get("mode", "general")
    lang = data.get("lang", "fa")
    temperature = data.get("temperature", 0.7)
    max_tokens = data.get("max_tokens", 2048)
    custom_prompt = (data.get("custom_prompt") or "").strip()[:400]
    imgs_base64 = data.get("images") or []
    if not imgs_base64 and data.get("image"):
        imgs_base64 = [data.get("image")]

    try:
        conn = get_db()
        cursor = conn.cursor()
        quota = get_user_quota_info(cursor, phone, name)

        if quota["is_blocked"]:
            conn.commit()
            conn.close()
            return jsonify({
                "status": "error",
                "limit_reached": True,
                "message": "حساب کاربری شما موقتاً مسدود شده است.",
                "quota": quota,
            })

        if quota["remaining"] <= 0:
            conn.commit()
            conn.close()
            limit_text = (
                f"سقف روزانه شما ({quota['daily_limit']} پیام در روز) به پایان رسیده است. "
                f"برای دریافت ۱۰ پیام در روز، ماهانه {SUBSCRIPTION_PRICE} به کارت {CARD_NUMBER} واریز کنید و اسکرین‌شات را در روبیکا به {RUBIKA_ID} بفرستید."
            )
            return jsonify({
                "status": "error",
                "limit_reached": True,
                "message": limit_text,
                "quota": quota,
            })

        cursor.execute(
            "SELECT role, content FROM chat_history WHERE phone = ? AND session_id = ? ORDER BY id ASC",
            (phone, sid),
        )
        rows = cursor.fetchall()

        gemini_history = []
        for r in rows[-16:]:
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

        reply = get_gemini_model_and_chat(
            gemini_history,
            message,
            pil_images,
            mode=mode,
            temperature=temperature,
            max_tokens=max_tokens,
            custom_prompt=custom_prompt,
            lang=lang,
        )

        if not reply:
            reply = "⚠️ تمامی کلیدها بررسی شدند اما پاسخی دریافت نشد یا سهمیه‌ها به اتمام رسیده است."

        stored_user_text = message + (f" [+{len(pil_images)} تصویر]" if pil_images else "")
        cursor.execute(
            "INSERT INTO chat_history (phone, session_id, role, content, timestamp) VALUES (?, ?, 'user', ?, ?)",
            (phone, sid, stored_user_text, str(datetime.datetime.now())),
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

        new_daily_used = quota["daily_used"] + 1
        cursor.execute(
            "UPDATE users SET text_count = text_count + 1, daily_date = ?, daily_used = ? WHERE phone = ?",
            (today_str(), new_daily_used, phone),
        )
        updated_quota = get_user_quota_info(cursor, phone, name)
        conn.commit()
        conn.close()

        return jsonify({"status": "success", "reply": reply, "quota": updated_quota})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/api/image", methods=["POST"])
def generate_image():
    data = request.json or {}
    prompt = (data.get("prompt") or "").strip()
    neg_prompt = (data.get("negative_prompt") or "").strip()
    style = data.get("style", "photorealistic, ultra detailed, 8k")
    width = int(data.get("width") or 1024)
    height = int(data.get("height") or 1024)
    count = max(1, min(4, int(data.get("count") or 1)))
    phone = data.get("phone")

    try:
        reply = get_gemini_model_and_chat(
            [],
            f"Translate and optimize this into a concise, vivid English image generation prompt (without extra commentary): {prompt}",
        )
        clean_reply = reply.split("<small")[0] if reply else prompt
        base_p = f"{clean_reply.strip().replace(chr(10), ' ')}, {style}"
        if neg_prompt:
            base_p += f", avoid {neg_prompt}"

        image_urls = []
        for _ in range(count):
            encoded_p = urllib.parse.quote(base_p)
            rand_seed = random.randint(1, 999999)
            u = f"https://image.pollinations.ai/prompt/{encoded_p}?width={width}&height={height}&nologo=true&seed={rand_seed}"
            image_urls.append(u)

        if phone:
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET image_count = image_count + ? WHERE phone = ?", (len(image_urls), phone))
            conn.commit()
            conn.close()

        return jsonify({"status": "success", "image_url": image_urls[0], "images": image_urls})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
