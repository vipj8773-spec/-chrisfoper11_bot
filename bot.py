import os
import sqlite3
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

ADMIN_IDS = [8783427206]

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
cursor.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, username TEXT, balance INTEGER DEFAULT 0, matches INTEGER DEFAULT 0, wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, pin TEXT DEFAULT 'Not Set')")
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

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    d = get_user(u.id, u.first_name, u.username)
    if update.effective_chat.type == "private":
        await update.message.reply_text(card_text(d), parse_mode="HTML", reply_markup=kb())
    else:
        await update.message.reply_text("अपना बैलेंस देखने के लिए मुझे पर्सनल (DM) में /start भेजें।")

async def refresh(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    d = get_user(q.from_user.id, q.from_user.first_name, q.from_user.username)
    try:
        await q.edit_message_text(card_text(d), parse_mode="HTML", reply_markup=kb())
        await q.answer("अपडेट हो गया! ✅")
    except Exception:
        await q.answer("पहले से अपडेटेड है।")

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
            return None, None, "❌ यूज़र नहीं मिला (पहले यूज़र से /start करवाएं या ID लिखें)।"
        return d, int(args[-1]), None
    return None, None, "⚠️ तरीका: <code>/add Neha 500</code> या Reply करके <code>/add 500</code>"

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
        await update.message.reply_text("⚠️ लिखें: <code>/info Neha</code>", parse_mode="HTML")
        return
    await update.message.reply_text(card_text(d), parse_mode="HTML")

def main():
    threading.Thread(target=run_web, daemon=True).start()
    token = os.environ.get("BOT_TOKEN") or os.environ.get("TOKEN")
    app = Application.builder().token(token.strip()).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("pin", pin_cmd))
    app.add_handler(CommandHandler("add", add_bal))
    app.add_handler(CommandHandler(["cut", "minus"], cut_bal))
    app.add_handler(CommandHandler(["info", "bal"], info_cmd))
    app.add_handler(CallbackQueryHandler(refresh, pattern="^ref$"))
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
