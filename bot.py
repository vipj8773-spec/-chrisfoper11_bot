import os, sqlite3, threading, asyncio
from datetime import datetime, timezone, timedelta
from http.server import HTTPServer, BaseHTTPRequestHandler
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

TOKEN = "9149977876:AAE-Gwzs5Uy_150JLYChC8FQNchMekWvB_o"
ADMIN_IDS = [8783427206]
COMM = 5
IST = timezone(timedelta(hours=5, minutes=30))

class Web(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
    def log_message(self, *a): pass

conn = sqlite3.connect("bot_database.db", check_same_thread=False)
c = conn.cursor()
c.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, username TEXT, balance INTEGER DEFAULT 0, matches INTEGER DEFAULT 0, wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, pin TEXT DEFAULT 'Not Set')")
c.execute("CREATE TABLE IF NOT EXISTS tables (uid INTEGER PRIMARY KEY AUTOINCREMENT, t_no INT, t_date TEXT, chat_id INT, msg_id INT, p1_id INT, p1_n TEXT, p1_u TEXT, p2_id INT, p2_n TEXT, p2_u TEXT, amt INT, gtype TEXT, status TEXT DEFAULT 'ACTIVE')")
c.execute("CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT)")
conn.commit()

def today_str():
    return datetime.now(IST).strftime("%Y-%m-%d")

def next_table_no():
    c.execute("SELECT MAX(t_no) FROM tables WHERE t_date=?", (today_str(),))
    m = c.fetchone()[0]
    return (m + 1) if m else 1

def get_u(uid, name="User", uname=None):
    c.execute("SELECT * FROM users WHERE id=?", (uid,))
    r = c.fetchone()
    un = f"@{uname}" if uname else "Not Set"
    if not r:
        c.execute("INSERT INTO users VALUES (?,?,?,0,0,0,0,'Not Set')", (uid, name or "User", un))
    else:
        c.execute("UPDATE users SET name=?, username=? WHERE id=?", (name or r[1], un if uname else r[2], uid))
    conn.commit()
    c.execute("SELECT * FROM users WHERE id=?", (uid,))
    r = c.fetchone()
    return {"id": r[0], "name": r[1], "username": r[2], "bal": r[3], "m": r[4], "w": r[5], "l": r[6], "pin": r[7]}

async def auto_save(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user and not update.effective_user.is_bot:
        u = update.effective_user; get_u(u.id, u.first_name, u.username)

def find_u(q):
    q = q.strip().lower()
    if q.isdigit(): return get_u(int(q), f"User {q}")
    cq = q.lstrip("@")
    c.execute("SELECT * FROM users")
    for r in c.fetchall():
        if cq in [(r[2] or "").lstrip("@").lower(), (r[1] or "").lower()] or cq in (r[1] or "").lower():
            return {"id": r[0], "name": r[1], "username": r[2], "bal": r[3], "m": r[4], "w": r[5], "l": r[6], "pin": r[7]}
    return None

async def del_later(msg, sec=6):
    await asyncio.sleep(sec)
    try: await msg.delete()
    except Exception: pass

async def update_pinned_list(bot, chat_id):
    if not chat_id or chat_id > 0: return
    c.execute("SELECT name, username, balance FROM users WHERE balance > 0 ORDER BY balance DESC")
    rows = c.fetchall()
    lines = [f"• {r[1] if r[1] != 'Not Set' else r[0]}: <b>₹{r[2]}</b>" for r in rows] if rows else ["• अभी किसी के पास बैलेंस नहीं है।"]
    txt = "📋 <b>GROUP BALANCE CHECKLIST</b>\n\n" + "\n".join(lines)
    c.execute("SELECT v FROM settings WHERE k=?", (f"pin_{chat_id}",))
    res = c.fetchone()
    try:
        if res:
            await bot.edit_message_text(chat_id=chat_id, message_id=int(res[0]), text=txt, parse_mode="HTML")
            return
    except Exception: pass
    try:
        m = await bot.send_message(chat_id=chat_id, text=txt, parse_mode="HTML")
        await bot.pin_chat_message(chat_id=chat_id, message_id=m.message_id, disable_notification=True)
        c.execute("REPLACE INTO settings (k, v) VALUES (?, ?)", (f"pin_{chat_id}", str(m.message_id)))
        conn.commit()
    except Exception: pass

def card(d):
    return f"🪪 <b>{d['name']}'s INFO</b>\n\n💠 <b>Balance:</b> ₹{d['bal']}\n📊 <b>Stats:</b> {d['m']} matches | 🏆 {d['w']} wins | ❌ {d['l']} losses\n👤 <b>Username:</b> {d['username']}\n🆔 <b>User ID:</b> <code>{d['id']}</code>\n🔐 <b>PIN:</b> {d['pin']}"

def table_text(t_no, p1_n, p2_n, amt, gtype, win_p=0, cancelled=False):
    p1_m = " ✅" if win_p == 1 else ""
    p2_m = " ✅" if win_p == 2 else ""
    ft = "\n\n❌ <b>CANCELLED</b>" if cancelled else ""
    return f"<b>TABLE NO {t_no}</b>\n\n(1). {p1_n}{p1_m}\n\n(2). {p2_n}{p2_m}\n\n<b>₹{amt}</b> 🎲 <b>{gtype}</b>{ft}"

def table_kb(uid):
    try:
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("🏆 P1 W", callback_data=f"tw_{uid}_1", api_kwargs={"style": "primary"}), InlineKeyboardButton("🏆 P2 W", callback_data=f"tw_{uid}_2", api_kwargs={"style": "primary"})],
            [InlineKeyboardButton("❌ CANCEL", callback_data=f"tc_{uid}", api_kwargs={"style": "danger"})]
        ])
    except Exception:
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("🏆 P1 W", callback_data=f"tw_{uid}_1"), InlineKeyboardButton("🏆 P2 W", callback_data=f"tw_{uid}_2")],
            [InlineKeyboardButton("❌ CANCEL", callback_data=f"tc_{uid}")]
        ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user; d = get_u(u.id, u.first_name, u.username)
    if update.effective_chat.type == "private":
        await update.message.reply_text(card(d), parse_mode="HTML", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔄 REFRESH", callback_data="ref")]]))
    else:
        await update.message.reply_text("बैलेंस देखने के लिए पर्सनल (DM) में /start भेजें।")

async def pin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u, args = update.effective_user, context.args
    if u.id in ADMIN_IDS and (update.message.reply_to_message or len(args) >= 2):
        if update.message.reply_to_message:
            t = update.message.reply_to_message.from_user; td = get_u(t.id, t.first_name, t.username); np = args[0] if args else ""
        else:
            np = args[-1]; td = find_u(" ".join(args[:-1]))
            if not td: return await update.message.reply_text("❌ यूज़र नहीं मिला।")
        if not np.isdigit() or not (4 <= len(np) <= 6): return await update.message.reply_text("⚠️ PIN 4-6 अंक लिखें।")
        c.execute("UPDATE users SET pin=? WHERE id=?", (np, td["id"])); conn.commit()
        return await update.message.reply_text(f"🔐 <b>{td['name']}</b> का PIN <code>{np}</code> सेट हुआ।", parse_mode="HTML")
    if not args or not args[0].isdigit() or not (4 <= len(args[0]) <= 6):
        return await update.message.reply_text("⚠️ लिखें: <code>/pin 1234</code>", parse_mode="HTML")
    get_u(u.id, u.first_name, u.username); c.execute("UPDATE users SET pin=? WHERE id=?", (args[0], u.id)); conn.commit()
    await update.message.reply_text(f"✅ आपका नया PIN <code>{args[0]}</code> सेट हो गया!", parse_mode="HTML")

def p_amt(update, args):
    if update.message.reply_to_message:
        if not args or not args[0].isdigit(): return None, None, "⚠️ लिखें: <code>/add 500</code>"
        t = update.message.reply_to_message.from_user; return get_u(t.id, t.first_name, t.username), int(args[0]), None
    if len(args) >= 2 and args[-1].isdigit():
        d = find_u(" ".join(args[:-1]))
        return (d, int(args[-1]), None) if d else (None, None, "❌ यूज़र नहीं मिला।")
    return None, None, "⚠️ तरीका: <code>/add @username 500</code>"

async def add_b(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    try: await update.message.delete()
    except Exception: pass
    d, amt, err = p_amt(update, context.args)
    if err:
        m = await context.bot.send_message(update.effective_chat.id, err, parse_mode="HTML")
        return asyncio.create_task(del_later(m, 6))
    nb = d["bal"] + amt; c.execute("UPDATE users SET balance=? WHERE id=?", (nb, d["id"])); conn.commit()
    m = await context.bot.send_message(update.effective_chat.id, f"✅ <b>{d['username']}</b> में ₹{amt} जोड़े गए।\n💰 नया बैलेंस: <b>₹{nb}</b>", parse_mode="HTML")
    asyncio.create_task(del_later(m, 6))
    await update_pinned_list(context.bot, update.effective_chat.id)

async def cut_b(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    try: await update.message.delete()
    except Exception: pass
    d, amt, err = p_amt(update, context.args)
    if err:
        m = await context.bot.send_message(update.effective_chat.id, err, parse_mode="HTML")
        return asyncio.create_task(del_later(m, 6))
    nb = max(0, d["bal"] - amt); c.execute("UPDATE users SET balance=? WHERE id=?", (nb, d["id"])); conn.commit()
    m = await context.bot.send_message(update.effective_chat.id, f"🔻 <b>{d['username']}</b> से ₹{amt} काटे गए।\n💰 नया बैलेंस: <b>₹{nb}</b>", parse_mode="HTML")
    asyncio.create_task(del_later(m, 6))
    await update_pinned_list(context.bot, update.effective_chat.id)

async def info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    if update.message.reply_to_message:
        t = update.message.reply_to_message.from_user; d = get_u(t.id, t.first_name, t.username)
    elif context.args:
        d = find_u(" ".join(context.args))
        if not d: return await update.message.reply_text("❌ यूज़र नहीं मिला।")
    else: return await update.message.reply_text("⚠️ लिखें: <code>/info @username</code>", parse_mode="HTML")
    await update.message.reply_text(card(d), parse_mode="HTML")

async def new_t(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    try: await update.message.delete()
    except Exception: pass
    args = context.args
    if len(args) < 3 or not args[2].isdigit():
        m = await context.bot.send_message(update.effective_chat.id, "⚠️ लिखें: <code>/new @user1 @user2 100 full</code>", parse_mode="HTML")
