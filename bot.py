import os
import sqlite3
import threading
import traceback
from http.server import HTTPServer, BaseHTTPRequestHandler
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

# यहाँ अपनी टेलीग्राम User ID डालें
ADMIN_IDS = [8783427206]

# Render Web Service को चालू रखने के लिए डमी वेब सर्वर
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running!")

    def log_message(self, format, *args):
        pass

def start_web_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    server.serve_forever()

# स्थायी डेटाबेस (SQLite)
conn = sqlite3.connect("bot_database.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        name TEXT,
        username TEXT,
        balance INTEGER DEFAULT 0,
        matches INTEGER DEFAULT 0,
        wins INTEGER DEFAULT 0,
        losses INTEGER DEFAULT 0,
        pin TEXT DEFAULT 'Not Set'
    )
""")
conn.commit()

def get_or_create_user(uid, name="User", username=None):
    cursor.execute("SELECT * FROM users WHERE id = ?", (uid,))
    row = cursor.fetchone()
    uname_str = f"@{username}" if username else "Not Set"

    if not row:
        cursor.execute(
            "INSERT INTO users (id, name, username, balance, matches, wins, losses, pin) VALUES (?, ?, ?, 0, 0, 0, 0, 'Not Set')",
            (uid, name or "User", uname_str)
        )
        conn.commit()
    else:
        new_name = name if (name and name != "User") else row[1]
        new_uname = uname_str if username else row[2]
        cursor.execute("UPDATE users SET name = ?, username = ? WHERE id = ?", (new_name, new_uname, uid))
        conn.commit()

    cursor.execute("SELECT * FROM users WHERE id = ?", (uid,))
    r = cursor.fetchone()
    return {
        "id": r[0], "name": r[1], "username": r[2],
        "balance": r[3], "matches": r[4], "wins": r[5],
        "losses": r[6], "pin": r[7]
    }

def update_user_field(uid, field, value):
    cursor.execute(f"UPDATE users SET {field} = ? WHERE id = ?", (value, uid))
    conn.commit()

def find_user_by_query(query_str):
    q = query_str.strip().lower()
    if q.isdigit():
        uid = int(q)
        return get_or_create_user(uid, name=f"User {uid}")

    clean_q = q.lstrip("@")
    cursor.execute("SELECT * FROM users")
    for r in cursor.fetchall():
        uname = (r[2] or "").lstrip("@").lower()
        fname = (r[1] or "").lower()
        if clean_q == uname or clean_q == fname or clean_q in fname:
            return {
                "id": r[0], "name": r[1], "username": r[2],
                "balance": r[3], "matches": r[4], "wins": r[5],
                "losses": r[6], "pin": r[7]
            }
    return None

def build_profile_text(data):
    return (
        f"🪪 <b>{data['name']}'s INFO</b>\n\n"
        f"💠 <b>Balance:</b> ₹{data['balance']}\n"
        f"📊 <b>Stats:</b> {data['matches']} matches | 🏆 {data['wins']} wins | ❌ {data['losses']} losses\n"
        f"👤 <b>Username:</b> {data['username']}\n"
        f"🆔 <b>User ID:</b> <code>{data['id']}</code>\n"
        f"🔐 <b>PIN:</b> {data['pin']}"
    )

def get_refresh_keyboard():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔄 REFRESH", callback_data="refresh_profile")]])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    data = get_or_create_user(user.id, user.first_name, user.username)

    if update.effective_chat.type == "private":
        await update.message.reply_text(
            build_profile_text(data),
            parse_mode="HTML",
            reply_markup=get_refresh_keyboard()
        )
    else:
        await update.message.reply_text(f"नमस्ते {user.first_name}! अपना प्रोफाइल और बैलेंस देखने के लिए मुझे पर्सनल (DM) में /start भेजें।")

async def refresh_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    data = get_or_create_user(user.id, user.first_name, user.username)

    try:
        await query.edit_message_text(
            text=build_profile_text(data),
            parse_mode="HTML",
            reply_markup=get_refresh_keyboard()
        )
        await query.answer("अपडेट हो गया! ✅")
    except Exception:
        await query.answer("पहले से अपडेटेड है।")

async def set_pin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    args = context.args

    if user.id in ADMIN_IDS and (update.message.reply_to_message or len(args) >= 2):
        if update.message.reply_to_message:
            if not args:
                await update.message.reply_text("⚠️ लिखें: <code>/pin 1234</code>", parse_mode="HTML")
                return
            target_u = update.message.reply_to_message.from_user
            target_data = get_or_create_user(target_u.id, target_u.first_name, target_u.username)
            new_pin = args[0]
        else:
            new_pin = args[-1]
            target_data = find_user_by_query(" ".join(args[:-1]))
            if not target_data:
                await update.message.reply_text("❌ यूज़र नहीं मिला।")
                return

        if not new_pin.isdigit() or not (4 <= len(new_pin) <= 6):
            await update.message.reply_text("⚠️ PIN 4 से 6 अंकों का नंबर होना चाहिए (जैसे: <code>1234</code>)", parse_mode="HTML")
            return

        update_user_field(target_data["id"], "pin", new_pin)
        await update.message.reply_text(
            f"🔐 <b>{target_data['name']}</b> का नया PIN <code>{new_pin}</code> सेट कर दिया गया है।",
            parse_mode="HTML"
        )
        return

    if not args:
        await update.message.reply_text(
            "🔐 <b>अपना PIN सेट करने के लिए लिखें:</b>\n<code>/pin 1234</code> (4 से 6 अंकों का नंबर)",
            parse_mode="HTML"
        )
        return

    new_pin = args[0]
    if not new_pin.isdigit() or not (4 <= len(new_pin) <= 6):
        await update.message.reply_text("⚠️ PIN केवल 4 से 6 अंकों का नंबर होना चाहिए (जैसे: <code>/pin 1234</code>)", parse_mode="HTML")
        return

    get_or_create_user(user.id, user.first_name, user.username)
    update_user_field(user.id, "pin", new_pin)
    await update.message.reply_text(
        f"✅ आपका नया PIN <code>{new_pin}</code> सेट हो गया है!\nअब पर्सनल में /start या REFRESH दबाकर देख सकते हैं।",
        parse_mode="HTML"
    )

def parse_target_and_amount(update: Update, args):
    if update.message.reply_to_message:
        if not args or not args[0].isdigit():
            return None, None, "⚠️ सही अमाउंट लिखें (जैसे: <code>/add 500</code>)"
        target_u = update.message.reply_to_message.from_user
        data = get_or_create_user(target_u.id, target_u.first_name, target_u.username)
        return data, int(args[0]), None

    if len(args) >= 2:
        if not args[-1].isdigit():
            return None, None, "⚠️ आख़िर में सही अमाउंट लिखें (जैसे: <code>/add @username 500</code>)"
        amount = int(args[-1])
        user_query = " ".join(args[:-1])
        data = find_user_by_query(user_query)
        if not data:
            return None, None, f"❌ <b>'{user_query}'</b> नहीं मिला। यूज़र से बॉट को <b>/start</b> करने को कहें या उनकी <b>User ID</b> लिखें।"
        return data, amount, None

    return None, None, "⚠️ तरीका: <code>/add @username 500</code> या <code>/add Neha 500</code> या Reply करके <code>/add 500</code>"

async def add_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return

    data, amount, error = parse_target_and_amount(update, context.args)
    if error:
        await update.message.reply_text(error, parse_mode="HTML")
        return

    new_bal = data["balance"] + amount
    update_user_field(data["id"], "balance", new_bal)
    await update.message.reply_text(
        f"✅ <b>{data['name']}</b> ({data['username']}) के खाते में <b>₹{amount}</b> जोड़ दिए गए।\n"
        f"💰 नया बैलेंस: <b>₹{new_bal}</b>",
        parse_mode="HTML"
    )

async def cut_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return

    data, amount, error = parse_target_and_amount(update, context.args)
    if error:
        await update.message.reply_text(error, parse_mode="HTML")
        return

    new_bal = max(0, data["balance"] - amount)
    update_user_field(data["id"], "balance", new_bal)
    await update.message.reply_text(
        f"🔻 <b>{data['name']}</b> ({data['username']}) के खाते से <b>₹{amount}</b> काटे गए।\n"
        f"💰 नया बैलेंस: <b>₹{new_bal}</b>",
        parse_mode="HTML"
    )

async def check_info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return

    if update.message.reply_to_message:
        u = update.message.reply_to_message.from_user
        data = get_or_create_user(u.id, u.first_name, u.username)
    elif context.args:
        query = " ".join(context.args)
        data = find_user_by_query(query)
        if not data:
            await update.message.reply_text(f"❌ '{query}' नहीं मिला।")
            return
    else:
        await update.message.reply_text("⚠️ लिखें: <code>/info @username</code> या <code>/info Neha</code>", parse_mode="HTML")
        return

    await update.message.reply_text(build_profile_text(data), parse_mode="HTML")

def main():
    # पहले वेब सर्वर को बैकग्राउंड में चालू करें ताकि Render पोर्ट डिटेक्ट कर सके
    threading.Thread(target=start_web_server, daemon=True).start()

    try:
        TOKEN = os.environ.get("BOT_TOKEN") or os.environ.get("TOKEN")
        if not TOKEN:
            print("ERROR: BOT_TOKEN नहीं मिला!")
