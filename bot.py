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
    return asyncio.create_task(del_later(m, 6))
    p1, p2, amt, gt = find_u(args[0]), find_u(args[1]), int(args[2]), (" ".join(args[3:]) if len(args) > 3 else "full")
    if not p1 or not p2:
        m = await context.bot.send_message(update.effective_chat.id, "❌ खिलाड़ी नहीं मिला।")
        return asyncio.create_task(del_later(m, 6))
    if p1["bal"] < amt or p2["bal"] < amt:
        m = await context.bot.send_message(update.effective_chat.id, "⚠️ किसी खिलाड़ी का बैलेंस कम है!")
        return asyncio.create_task(del_later(m, 6))
    t_no, td, cid = next_table_no(), today_str(), update.effective_chat.id
    c.execute("UPDATE users SET balance=balance-?, matches=matches+1 WHERE id=?", (amt, p1["id"]))
    c.execute("UPDATE users SET balance=balance-?, matches=matches+1 WHERE id=?", (amt, p2["id"]))
    c.execute("INSERT INTO tables (t_no,t_date,chat_id,msg_id,p1_id,p1_n,p1_u,p2_id,p2_n,p2_u,amt,gtype) VALUES (?,?,?,0,?,?,?,?,?,?,?,?)", (t_no, td, cid, p1["id"], p1["name"], args[0], p2["id"], p2["name"], args[1], amt, gt))
    uid = c.lastrowid; conn.commit()
    sent = await context.bot.send_message(chat_id=cid, text=table_text(t_no, p1["name"], p2["name"], amt, gt), parse_mode="HTML", reply_markup=table_kb(uid))
    c.execute("UPDATE tables SET msg_id=? WHERE uid=?", (sent.message_id, uid)); conn.commit()
    await update_pinned_list(context.bot, cid)

async def process_win(bot, t, ch):
    prize = (t[11] * 2) - int((t[11] * 2 * COMM) / 100)
    wid, lid = (t[5], t[8]) if ch == 1 else (t[8], t[5])
    c.execute("UPDATE users SET balance=balance+?, wins=wins+1 WHERE id=?", (prize, wid))
    c.execute("UPDATE users SET losses=losses+1 WHERE id=?", (lid,))
    c.execute("UPDATE tables SET status='DONE' WHERE uid=?", (t[0],)); conn.commit()
    try: await bot.edit_message_text(chat_id=t[3], message_id=t[4], text=table_text(t[1], t[6], t[9], t[11], t[12], win_p=ch), parse_mode="HTML")
    except Exception: pass
    await update_pinned_list(bot, t[3])

async def process_cancel(bot, t):
    c.execute("UPDATE users SET balance=balance+?, matches=MAX(0,matches-1) WHERE id=?", (t[11], t[5]))
    c.execute("UPDATE users SET balance=balance+?, matches=MAX(0,matches-1) WHERE id=?", (t[11], t[8]))
    c.execute("UPDATE tables SET status='CANCELLED' WHERE uid=?", (t[0],)); conn.commit()
    try: await bot.edit_message_text(chat_id=t[3], message_id=t[4], text=table_text(t[1], t[6], t[9], t[11], t[12], cancelled=True), parse_mode="HTML")
    except Exception: pass
    await update_pinned_list(bot, t[3])

async def cb_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; data = q.data
    if data == "ref":
        d = get_u(q.from_user.id, q.from_user.first_name, q.from_user.username)
        try: await q.edit_message_text(card(d), parse_mode="HTML", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔄 REFRESH", callback_data="ref")]])); await q.answer("अपडेट! ✅")
        except: await q.answer("अपडेटेड है।")
        return
    if q.from_user.id not in ADMIN_IDS:
        return await q.answer("⚠️ केवल Admin ही दबा सकते हैं!", show_alert=True)
    parts = data.split("_")
    c.execute("SELECT * FROM tables WHERE uid=? AND status='ACTIVE'", (int(parts[1]),))
    t = c.fetchone()
    if not t: return await q.answer("टेबल पहले ही बंद है।", show_alert=True)
    if parts[0] == "tw":
        await process_win(context.bot, t, int(parts[2])); await q.answer("Winner अपडेट! ✅")
    elif parts[0] == "tc":
        await process_cancel(context.bot, t); await q.answer("Table कैंसल! ↩️")

async def win_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    args = context.args
    if len(args) < 2 or not args[0].isdigit() or args[1] not in ["1", "2"]:
        return await update.message.reply_text("⚠️ लिखें: <code>/win 1 1</code>", parse_mode="HTML")
    c.execute("SELECT * FROM tables WHERE t_no=? AND t_date=? AND status='ACTIVE'", (int(args[0]), today_str()))
    t = c.fetchone()
    if not t: return await update.message.reply_text("❌ आज की यह एक्टिव टेबल नहीं मिली।")
    await process_win(context.bot, t, int(args[1]))

async def del_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    if not context.args or not context.args[0].isdigit(): return await update.message.reply_text("⚠️ लिखें: <code>/del 1</code>", parse_mode="HTML")
    c.execute("SELECT * FROM tables WHERE t_no=? AND t_date=? AND status='ACTIVE'", (int(context.args[0]), today_str()))
    t = c.fetchone()
    if not t: return await update.message.reply_text("❌ आज की यह एक्टिव टेबल नहीं मिली।")
    await process_cancel(context.bot, t)

async def active_t(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    c.execute("SELECT t_no, p1_n, p2_n, amt, gtype FROM tables WHERE status='ACTIVE' AND t_date=?", (today_str(),))
    rows = c.fetchall()
    if not rows: return await update.message.reply_text("📭 कोई एक्टिव टेबल नहीं है।")
    msg = "🔥 <b>ACTIVE TABLES:</b>\n\n" + "\n".join([f"🎲 <b>TABLE NO {r[0]}</b> — ₹{r[3]} ({r[4]})\n(1). {r[1]} vs (2). {r[2]}\n" for r in rows])
    await update.message.reply_text(msg, parse_mode="HTML")

def main():
    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", int(os.environ.get("PORT", 10000))), Web).serve_forever(), daemon=True).start()
    tok = TOKEN if "यहाँ_" not in TOKEN else (os.environ.get("BOT_TOKEN") or "")
    app = Application.builder().token(tok.strip()).build()
    for cmd, fn in [("start", start), ("pin", pin_cmd), ("add", add_b), ("cut", cut_b), ("minus", cut_b), ("info", info), ("bal", info), ("new", new_t), ("active", active_t), ("tables", active_t), ("win", win_cmd), ("del", del_cmd), ("cancel", del_cmd)]:
        app.add_handler(CommandHandler(cmd, fn))
    app.add_handler(CallbackQueryHandler(cb_handler))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, auto_save))
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
