import os
import sqlite3
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

# यहाँ अपनी टेलीग्राम User ID डालें
ADMIN_IDS = [8783427206]

# विनिंग पर कमीशन प्रतिशत (0 रखेंगे तो पूरा डबल मिलेगा, 5 रखेंगे तो 5% कमीशन कटेगा)
COMMISSION_PERCENT = 5

class HealthCheck(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")
    def log_message(self, *args):
        pass

def run_web():
    port = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", port), HealthCheck).serve_forever()

conn = sqlite3.connect("bot_database.db", check_same_thread=False)
cursor = conn.cursor()

# यूज़र्स की टेबल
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

# एक्टिव गेम्स / टेबल्स की टेबल
cursor.execute("""
    CREATE TABLE IF NOT EXISTS tables (
        table_id INTEGER PRIMARY KEY AUTOINCREMENT,
        p1_id INTEGER,
        p1_name TEXT,
        p1_user TEXT,
        p2_id INTEGER,
        p2_name TEXT,
        p2_user TEXT,
        amount INTEGER,
        game_type TEXT,
        status TEXT DEFAULT 'ACTIVE'
    )
""")
conn.commit()

def get_user(uid, name="User", username=None):
    cursor.execute("SELECT * FROM users WHERE id = ?", (uid,))
    r = cursor.fetchone()
    uname = f"@{username}" if username else "Not Set"
    if not r:
        cursor.execute("INSERT INTO users VALUES (?, ?, ?, 0, 0, 0, 0, 'Not Set')", (uid, name or "User", uname))
        conn.commit()
    else:
        cursor.execute("UPDATE users SET name = ?, username = ? WHERE id = ?", (name or r[1], uname if username else r[2], uid))
        conn.commit()
    cursor.execute("SELECT * FROM users WHERE id = ?", (uid,))
    r = cursor.fetchone()
    return {"id": r[0], "name": r[1], "username": r[2], "balance": r[3], "matches": r[4], "wins": r[5], "losses": r[6], "pin": r[7]}

async def auto_save_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user and not update.effective_user.is_bot:
        u = update.effective_user
        get_user(u.id, u.first_name, u.username)

def find_user(q):
    q = q.strip().lower()
    if q.isdigit():
        return get_user(int(q), f"User {q}")
    cq = q.lstrip("@")
    cursor.execute("SELECT * FROM users")
    for r in cursor.fetchall():
        if cq in [(r[2] or "").lstrip("@").lower(), (r[1] or "").lower()] or cq in (r[1] or "").lower():
            return {"id": r[0], "name": r[1], "username": r[2], "balance": r[3], "matches": r[4], "wins": r[5], "losses": r[6], "pin": r[7]}
    return None

def card_text(d):
    return (
        f"🪪 <b>{d['name']}'s INFO</b>\n\n"
        f"💠 <b>Balance:</b> ₹{d['balance']}\n"
        f"📊 <b>Stats:</b> {d['matches']} matches | 🏆 {d['wins']} wins | ❌ {d['losses']} losses\n"
        f"👤 <b>Username:</b> {d['username']}\n"
        f"🆔 <b>User ID:</b> <code>{d['id']}</code>\n"
        f"🔐 <b>PIN:</b> {d['pin']}"
    )

def kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔄 REFRESH", callback_data="ref")]])

# 1. /start (पर्सनल में कार्ड और ग्रुप में मैसेज)
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    d = get_user(u.id, u.first_name, u.username)
    if update.effective_chat.type == "private":
        await update.message.reply_text(card_text(d), parse_mode="HTML", reply_markup=kb())
    else:
        await update.message.reply_text("अपना बैलेंस और कार्ड देखने के लिए मुझे पर्सनल (DM) में /start भेजें।")

# 2. REFRESH बटन
async def refresh(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    d = get_user(q.from_user.id, q.from_user.first_name, q.from_user.username)
    try:
        await q.edit_message_text(card_text(d), parse_mode="HTML", reply_markup=kb())
        await q.answer("अपडेट हो गया! ✅")
    except Exception:
        await q.answer("पहले से अपडेटेड है।")

# 3. /pin कमांड
async def pin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    args = context.args
    if u.id in ADMIN_IDS and (update.message.reply_to_message or len(args) >= 2):
        if update.message.reply_to_message:
            t = update.message.reply_to_message.from_user
            td = get_user(t.id, t.first_name, t.username)
            np = args[0] if args else ""
        else:
            np = args[-1]
            td = find_user(" ".join(args[:-1]))
            if not td:
                await update.message.reply_text("❌ यूज़र नहीं मिला।")
                return
        if not np.isdigit() or not (4 <= len(np) <= 6):
            await update.message.reply_text("⚠️ PIN 4-6 अंकों का नंबर होना चाहिए।")
            return
        cursor.execute("UPDATE users SET pin = ? WHERE id = ?", (np, td["id"]))
        conn.commit()
        await update.message.reply_text(f"🔐 <b>{td['name']}</b> का नया PIN <code>{np}</code> सेट हो गया।", parse_mode="HTML")
        return

    if not args or not args[0].isdigit() or not (4 <= len(args[0]) <= 6):
        await update.message.reply_text("⚠️ लिखें: <code>/pin 1234</code> (4-6 अंक)", parse_mode="HTML")
        return
    get_user(u.id, u.first_name, u.username)
    cursor.execute("UPDATE users SET pin = ? WHERE id = ?", (args[0], u.id))
    conn.commit()
    await update.message.reply_text(f"✅ आपका नया PIN <code>{args[0]}</code> सेट हो गया!", parse_mode="HTML")

def parse_amt(update: Update, args):
    if update.message.reply_to_message:
        if not args or not args[0].isdigit():
            return None, None, "⚠️ लिखें: <code>/add 500</code>"
        t = update.message.reply_to_message.from_user
        return get_user(t.id, t.first_name, t.username), int(args[0]), None
    if len(args) >= 2 and args[-1].isdigit():
        d = find_user(" ".join(args[:-1]))
        if not d:
            return None, None, "❌ यूज़र नहीं मिला (उनके मैसेज पर Reply करके /add लिखें)।"
        return d, int(args[-1]), None
    return None, None, "⚠️ तरीका: <code>/add @username 500</code> या Reply करके <code>/add 500</code>"

# 4. /add बैलेंस जोड़ना
async def add_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    d, amt, err = parse_amt(update, context.args)
    if err:
        await update.message.reply_text(err, parse_mode="HTML")
        return
    nb = d["balance"] + amt
    cursor.execute("UPDATE users SET balance = ? WHERE id = ?", (nb, d["id"]))
    conn.commit()
    await update.message.reply_text(f"✅ <b>{d['name']}</b> के खाते में ₹{amt} जोड़े गए।\n💰 नया बैलेंस: <b>₹{nb}</b>", parse_mode="HTML")

# 5. /minus या /cut बैलेंस काटना
async def cut_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    d, amt, err = parse_amt(update, context.args)
    if err:
        await update.message.reply_text(err, parse_mode="HTML")
        return
    nb = max(0, d["balance"] - amt)
    cursor.execute("UPDATE users SET balance = ? WHERE id = ?", (nb, d["id"]))
    conn.commit()
    await update.message.reply_text(f"🔻 <b>{d['name']}</b> के खाते से ₹{amt} काटे गए।\n💰 नया बैलेंस: <b>₹{nb}</b>", parse_mode="HTML")

# 6. /info या /bal किसी का कार्ड देखना
async def info_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    if update.message.reply_to_message:
        t = update.message.reply_to_message.from_user
        d = get_user(t.id, t.first_name, t.username)
    elif context.args:
        d = find_user(" ".join(context.args))
        if not d:
            await update.message.reply_text("❌ यूज़र नहीं मिला।")
            return
    else:
        await update.message.reply_text("⚠️ लिखें: <code>/info @username</code>", parse_mode="HTML")
        return
    await update.message.reply_text(card_text(d), parse_mode="HTML")

# 7. /new नया टेबल लगाना (/new @user1 @user2 100 FuLL BEST OF LUCK)
async def new_table(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    args = context.args
    if len(args) < 3 or not args[2].isdigit():
        await update.message.reply_text("⚠️ तरीका:\n<code>/new @user1 @user2 100 FuLL BEST OF LUCK</code>", parse_mode="HTML")
        return

    p1 = find_user(args[0])
    p2 = find_user(args[1])
    amt = int(args[2])
    gtype = " ".join(args[3:]) if len(args) > 3 else "FULL"

    if not p1 or not p2:
        await update.message.reply_text("❌ दोनों में से कोई एक खिलाड़ी डेटाबेस में नहीं मिला।")
        return
    if p1["balance"] < amt:
        await update.message.reply_text(f"⚠️ <b>{p1['name']}</b> के पास पर्याप्त बैलेंस नहीं है (मौजूदा: ₹{p1['balance']})।", parse_mode="HTML")
        return
    if p2["balance"] < amt:
        await update.message.reply_text(f"⚠️ <b>{p2['name']}</b> के पास पर्याप्त बैलेंस नहीं है (मौजूदा: ₹{p2['balance']})।", parse_mode="HTML")
        return

    cursor.execute("UPDATE users SET balance = balance - ?, matches = matches + 1 WHERE id = ?", (amt, p1["id"]))
    cursor.execute("UPDATE users SET balance = balance - ?, matches = matches + 1 WHERE id = ?", (amt, p2["id"]))
    cursor.execute(
        "INSERT INTO tables (p1_id, p1_name, p1_user, p2_id, p2_name, p2_user, amount, game_type, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE')",
        (p1["id"], p1["name"], args[0], p2["id"], p2["name"], args[1], amt, gtype)
    )
    tid = cursor.lastrowid
    conn.commit()

    await update.message.reply_text(
