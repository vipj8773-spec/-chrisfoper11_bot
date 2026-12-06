import os, sqlite3, threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

ADMIN_IDS = [8783427206]
COMM = 5

class Web(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
    def log_message(self, *a): pass

conn = sqlite3.connect("bot_database.db", check_same_thread=False)
c = conn.cursor()
c.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, username TEXT, balance INTEGER DEFAULT 0, matches INTEGER DEFAULT 0, wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, pin TEXT DEFAULT 'Not Set')")
c.execute("CREATE TABLE IF NOT EXISTS tables (id INTEGER PRIMARY KEY AUTOINCREMENT, p1_id INT, p1_n TEXT, p1_u TEXT, p2_id INT, p2_n TEXT, p2_u TEXT, amt INT, gtype TEXT, status TEXT DEFAULT 'ACTIVE')")
conn.commit()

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

def card(d):
    return f"🪪 <b>{d['name']}'s INFO</b>\n\n💠 <b>Balance:</b> ₹{d['bal']}\n📊 <b>Stats:</b> {d['m']} matches | 🏆 {d['w']} wins | ❌ {d['l']} losses\n👤 <b>Username:</b> {d['username']}\n🆔 <b>User ID:</b> <code>{d['id']}</code>\n🔐 <b>PIN:</b> {d['pin']}"

def kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔄 REFRESH", callback_data="ref")]])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user; d = get_u(u.id, u.first_name, u.username)
    if update.effective_chat.type == "private":
        await update.message.reply_text(card(d), parse_mode="HTML", reply_markup=kb())
    else:
        await update.message.reply_text("बैलेंस देखने के लिए पर्सनल (DM) में /start भेजें।")

async def ref(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; d = get_u(q.from_user.id, q.from_user.first_name, q.from_user.username)
    try: await q.edit_message_text(card(d), parse_mode="HTML", reply_markup=kb()); await q.answer("अपडेट! ✅")
    except: await q.answer("अपडेटेड है।")

async def pin(update: Update, context: ContextTypes.DEFAULT_TYPE):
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
    d, amt, err = p_amt(update, context.args)
    if err: return await update.message.reply_text(err, parse_mode="HTML")
    nb = d["bal"] + amt; c.execute("UPDATE users SET balance=? WHERE id=?", (nb, d["id"])); conn.commit()
    await update.message.reply_text(f"✅ <b>{d['name']}</b> में ₹{amt} जोड़े गए।\n💰 नया बैलेंस: <b>₹{nb}</b>", parse_mode="HTML")

async def cut_b(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    d, amt, err = p_amt(update, context.args)
    if err: return await update.message.reply_text(err, parse_mode="HTML")
    nb = max(0, d["bal"] - amt); c.execute("UPDATE users SET balance=? WHERE id=?", (nb, d["id"])); conn.commit()
    await update.message.reply_text(f"🔻 <b>{d['name']}</b> से ₹{amt} काटे गए।\n💰 नया बैलेंस: <b>₹{nb}</b>", parse_mode="HTML")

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
    args = context.args
    if len(args) < 3 or not args[2].isdigit():
        return await update.message.reply_text("⚠️ लिखें: <code>/new @user1 @user2 100 FULL</code>", parse_mode="HTML")
    p1, p2, amt, gt = find_u(args[0]), find_u(args[1]), int(args[2]), (" ".join(args[3:]) if len(args) > 3 else "FULL")
    if not p1 or not p2: return await update.message.reply_text("❌ खिलाड़ी नहीं मिला।")
    if p1["bal"] < amt or p2["bal"] < amt: return await update.message.reply_text("⚠️ किसी खिलाड़ी का बैलेंस कम है!")
    c.execute("UPDATE users SET balance=balance-?, matches=matches+1 WHERE id=?", (amt, p1["id"]))
    c.execute("UPDATE users SET balance=balance-?, matches=matches+1 WHERE id=?", (amt, p2["id"]))
    c.execute("INSERT INTO tables (p1_id,p1_n,p1_u,p2_id,p2_n,p2_u,amt,gtype) VALUES (?,?,?,?,?,?,?,?)", (p1["id"], p1["name"], args[0], p2["id"], p2["name"], args[1], amt, gt))
    tid = c.lastrowid; conn.commit()
    await update.message.reply_text(f"🎲 <b>TABLE #{tid} CONFIRMED!</b>\n\n1️⃣ {p1['name']} ({args[0]})\n2️⃣ {p2['name']} ({args[1]})\n💰 ₹{amt} | {gt}\n\n🏆 विनर: <code>/win {tid} 1</code> या <code>2</code>\n🗑️ डिलीट: <code>/del {tid}</code>", parse_mode="HTML")

async def active_t(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    c.execute("SELECT id,p1_n,p1_u,p2_n,p2_u,amt,gtype FROM tables WHERE status='ACTIVE'")
    rows = c.fetchall()
    if not rows: return await update.message.reply_text("📭 कोई एक्टिव टेबल नहीं है।")
    msg = "🔥 <b>ACTIVE TABLES:</b>\n\n" + "\n".join([f"🆔 <b>#{r[0]}</b> — ₹{r[5]} ({r[6]})\n1️⃣ {r[1]} ({r[2]})\n2️⃣ {r[3]} ({r[4]})\n" for r in rows])
    await update.message.reply_text(msg, parse_mode="HTML")

async def win_t(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    args = context.args
    if len(args) < 2 or not args[0].isdigit() or args[1] not in ["1", "2"]:
        return await update.message.reply_text("⚠️ लिखें: <code>/win 28 1</code>", parse_mode="HTML")
    tid, ch = int(args[0]), args[1]
    c.execute("SELECT * FROM tables WHERE id=? AND status='ACTIVE'", (tid,))
    t = c.fetchone()
    if not t: return await update.message.reply_text(f"❌ Table #{tid} नहीं मिली।")
    prize = (t[7] * 2) - int((t[7] * 2 * COMM) / 100)
    wid, wn, wu, lid = (t[1], t[2], t[3], t[4]) if ch == "1" else (t[4], t[5], t[6], t[1])
    c.execute("UPDATE users SET balance=balance+?, wins=wins+1 WHERE id=?", (prize, wid))
    c.execute("UPDATE users SET losses=losses+1 WHERE id=?", (lid,))
    c.execute("UPDATE tables SET status='DONE' WHERE id=?", (tid,)); conn.commit()
    await update.message.reply_text(f"🏆 <b>WINNER (Table #{tid}):</b> {wn} ({wu})\n💰 <b>Added:</b> ₹{prize}", parse_mode="HTML")

async def del_t(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    if not context.args or not context.args[0].isdigit(): return await update.message.reply_text("⚠️ लिखें: <code>/del 28</code>", parse_mode="HTML")
    tid = int(context.args[0])
    c.execute("SELECT * FROM tables WHERE id=? AND status='ACTIVE'", (tid,))
    t = c.fetchone()
    if not t: return await update.message.reply_text(f"❌ Table #{tid} एक्टिव नहीं है।")
    c.execute("UPDATE users SET balance=balance+?, matches=MAX(0,matches-1) WHERE id=?", (t[7], t[1]))
    c.execute("UPDATE users SET balance=balance+?, matches=MAX(0,matches-1) WHERE id=?", (t[7], t[4]))
    c.execute("DELETE FROM tables WHERE id=?", (tid,)); conn.commit()
    await update.message.reply_text(f"🗑️ <b>Table #{tid} डिलीट!</b> दोनों के ₹{t[7]} वापस कर दिए गए।", parse_mode="HTML")

def main():
    print("BOT STARTING...", flush=True)
    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", int(os.environ.get("PORT", 10000))), Web).serve_forever(), daemon=True).start()
    tok = "9149977876:AAE-Gwzs5Uy_150JLYChC8FQNchMekWvB_o"
    app = Application.builder().token(tok.strip()).build()
    for cmd, fn in [("start", start), ("pin", pin), ("add", add_b), ("cut", cut_b), ("minus", cut_b), ("info", info), ("bal", info), ("new", new_t), ("active", active_t), ("tables", active_t), ("win", win_t), ("del", del_t), ("cancel", del_t)]:
        app.add_handler(CommandHandler(cmd, fn))
    app.add_handler(CallbackQueryHandler(ref, pattern="^ref$"))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, auto_save))
    print("BOT IS LIVE NOW!", flush=True)
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
