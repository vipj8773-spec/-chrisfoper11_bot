import asyncio, logging, os, sqlite3
from threading import Thread
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
BOT_TOKEN = os.environ.get("BOT_TOKEN")
app = Flask(__name__)

@app.route("/")
def home():
    return "Ludo Bot Alive!"

def run_web():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))

conn = sqlite3.connect("ludo_bot.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, username TEXT, name TEXT, balance INTEGER DEFAULT 0)")
try:
    cursor.execute("ALTER TABLE users ADD COLUMN username TEXT")
except sqlite3.OperationalError:
    pass
conn.commit()

tables = {}
table_counter = 1

def save_user(user):
    if not user or user.is_bot:
        return
    uname = user.username.lower() if user.username else None
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (user.id,))
    if cursor.fetchone() is None:
        cursor.execute("INSERT INTO users VALUES (?, ?, ?, 0)", (user.id, uname, user.first_name))
    else:
        cursor.execute("UPDATE users SET username=?, name=? WHERE user_id=?", (uname, user.first_name, user.id))
    conn.commit()

def get_balance(user_id, name="Player", username=None):
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    if row is None:
        uname = username.lower() if username else None
        cursor.execute("INSERT INTO users VALUES (?, ?, ?, 0)", (user_id, uname, name))
        conn.commit()
        return 0
    return row[0]

def update_balance(user_id, amount, name="Player"):
    new_bal = max(0, get_balance(user_id, name) + amount)
    cursor.execute("UPDATE users SET balance=?, name=? WHERE user_id=?", (new_bal, name, user_id))
    conn.commit()
    return new_bal

def find_user(uname):
    cursor.execute("SELECT user_id, name FROM users WHERE username=?", (uname.lstrip("@").lower(),))
    return cursor.fetchone()

async def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    try:
        m = await context.bot.get_chat_member(update.effective_chat.id, user_id)
        return m.status in ["administrator", "creator"]
    except Exception:
        return False

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_user(u)
    await update.message.reply_text(f"👤 **{u.first_name}**\n💰 बैलेंस: **{get_balance(u.id, u.first_name, u.username)}**", parse_mode="Markdown")

async def check_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    save_user(update.effective_user)
    if update.message.reply_to_message:
        t = update.message.reply_to_message.from_user
        save_user(t)
        await update.message.reply_text(f"👤 **{t.first_name}** का बैलेंस: **{get_balance(t.id, t.first_name, t.username)}**", parse_mode="Markdown")
        return
    if context.args and context.args[0].startswith("@"):
        f = find_user(context.args[0])
        if f:
            await update.message.reply_text(f"👤 **{f[1]}** का बैलेंस: **{get_balance(f[0], f[1])}**", parse_mode="Markdown")
        else:
            await update.message.reply_text("❌ यूज़र रिकॉर्ड में नहीं है।")
        return
    u = update.effective_user
    await update.message.reply_text(f"👤 **{u.first_name}**\n💰 बैलेंस: **{get_balance(u.id, u.first_name, u.username)}**", parse_mode="Markdown")

def resolve_target(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.reply_to_message and context.args and context.args[0].isdigit():
        t = update.message.reply_to_message.from_user
        save_user(t)
        return t.id, t.first_name, int(context.args[0])
    if len(context.args) >= 2:
        amt = next((int(a) for a in context.args if a.isdigit()), None)
        u_arg = next((a for a in context.args if not a.isdigit()), None)
        if amt is None:
            return None, None, None
        for ent in (update.message.entities or []):
            if ent.type == "text_mention" and ent.user:
                save_user(ent.user)
                return ent.user.id, ent.user.first_name, amt
        if u_arg and u_arg.startswith("@"):
            f = find_user(u_arg)
            return (f[0], f[1], amt) if f else ("NOT_FOUND", u_arg, amt)
    return None, None, None

async def modify_bal(update: Update, context: ContextTypes.DEFAULT_TYPE, sign: int):
    if update.effective_chat.type == "private":
        return
    save_user(update.effective_user)
    if not await is_admin(update, context, update.effective_user.id):
        await update.message.reply_text("❌ सिर्फ एडमिन के लिए।")
        return
    tid, tname, amt = resolve_target(update, context)
    if tid == "NOT_FOUND":
        await update.message.reply_text(f"❌ **{tname}** का रिकॉर्ड नहीं मिला। मैसेज पर रिप्लाई करें।", parse_mode="Markdown")
        return
    if not tid or not amt or amt <= 0:
        await update.message.reply_text("⚠️ तरीका: रिप्लाई करके `/add 100` या `/minus 100`", parse_mode="Markdown")
        return
    nb = update_balance(tid, amt * sign, tname)
    act = "जोड़े गए" if sign > 0 else "काटे गए"
    await update.message.reply_text(f"✅ **{tname}** के खाते से **{amt}** {act}।\n💰 नया बैलेंस: **{nb}**", parse_mode="Markdown")

async def add_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await modify_bal(update, context, 1)

async def minus_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await modify_bal(update, context, -1)

async def handle_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global table_counter
    if not update.message or update.effective_chat.type == "private" or not update.message.text:
        return
    save_user(update.effective_user)
    if update.message.reply_to_message:
        save_user(update.message.reply_to_message.from_user)
    lines = [l.strip() for l in update.message.text.strip().splitlines() if l.strip()]
    if len(lines) < 3:
        return
    parts = lines[-1].split()
    if not parts or not parts[0].isdigit() or int(parts[0]) <= 0:
        return
    amount = int(parts[0])
    if not await is_admin(update, context, update.effective_user.id):
        return
    players = []
    for ent in (update.message.entities or []):
        if ent.type == "text_mention" and ent.user and not ent.user.is_bot:
            save_user(ent.user)
            if not any(p[0] == ent.user.id for p in players):
                players.append((ent.user.id, ent.user.first_name))
    for line in lines[:-1]:
        if len(players) >= 2:
            break
        for w in line.split():
            if w.startswith("@"):
                f = find_user(w)
                if f and not any(p[0] == f[0] for p in players):
                    players.append((f[0], f[1]))
                    break
    if len(players) < 2:
        m = await update.message.reply_text("❌ दोनों खिलाड़ियों का रिकॉर्ड नहीं मिला। पहले उनसे मैसेज करवाएं।")
        await asyncio.sleep(5)
        try:
            await m.delete()
        except Exception:
            pass
        return
    (p1_id, p1_name), (p2_id, p2_name) = players[0], players[1]
    b1, b2 = get_balance(p1_id, p1_name), get_balance(p2_id, p2_name)
    if b1 < amount or b2 < amount:
        low = p1_name if b1 < amount else p2_name
        await update.message.reply_text(f"❌ **{low}** के पास पर्याप्त बैलेंस नहीं है!", parse_mode="Markdown")
        return
    update_balance(p1_id, -amount, p1_name)
    update_balance(p2_id, -amount, p2_name)
    tid, prize = table_counter, amount * 2
    table_counter += 1
    tables[tid] = {"p1_id": p1_id, "p1_name": p1_name, "p2_id": p2_id, "p2_name": p2_name, "amount": amount, "prize": prize}
    kb = [[InlineKeyboardButton(f"🏆 {p1_name} Win", callback_data=f"win_{tid}_{p1_id}"), InlineKeyboardButton(f"🏆 {p2_name} Win", callback_data=f"win_{tid}_{p2_id}")], [InlineKeyboardButton("❌ Cancel Match", callback_data=f"cancel_{tid}")]]
    await update.message.reply_text(f"🔥 **मैच शुरू! (Table #{tid})**\n\n1️⃣ {p1_name} vs 2️⃣ {p2_name}\n🎮 गेम: {lines[-1]}\n💰 कुल प्राइज: **{prize}**\n\nगेम पूरा होने पर विजेता चुनें 👇", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not await is_admin(update, context, q.from_user.id):
        await q.answer("❌ सिर्फ एडमिन के लिए!", show_alert=True)
        return
    data = q.data.split("_")
    act, tid = data[0], int(data[1])
    if tid not in tables:
        await q.answer("⚠️ यह मैच पहले ही पूरा हो चुका है।", show_alert=True)
        return
    m = tables.pop(tid)
    if act == "win":
        wid = int(data[2])
        wname = m["p1_name"] if wid == m["p1_id"] else m["p2_name"]
        nb = update_balance(wid, m["prize"], wname)
        await q.answer(f"✅ {wname} विजेता!")
        await q.edit_message_text(f"🏆 **परिणाम (Table #{tid})**\n\n🎉 विजेता: **{wname}**\n💰 इनाम: **{m['prize']}** (नया बैलेंस: {nb})", parse_mode="Markdown")
    else:
        update_balance(m["p1_id"], m["amount"], m["p1_name"])
        update_balance(m["p2_id"], m["amount"], m["p2_name"])
        await q.answer("❌ मैच कैंसिल!")
        await q.edit_message_text(f"❌ **मैच कैंसिल (Table #{tid})**\n\nदोनों खिलाड़ियों के **{m['amount']}** पॉइंट्स वापस कर दिए गए हैं।", parse_mode="Markdown")

def main():
    if not BOT_TOKEN:
        logging.error("BOT_TOKEN नहीं मिला!")
        return
    Thread(target=run_web, daemon=True).start()
    app_bot = Application.builder().token(BOT_TOKEN).build()
    app_bot.add_handler(CommandHandler("start", start))
    app_bot.add_handler(CommandHandler(["bal", "balance"], check_bal))import asyncio, logging, os, sqlite3
from threading import Thread
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
BOT_TOKEN = os.environ.get("BOT_TOKEN")
app = Flask(__name__)

@app.route("/")
def home():
    return "Ludo Bot Alive!"

def run_web():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))

conn = sqlite3.connect("ludo_bot.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, username TEXT, name TEXT, balance INTEGER DEFAULT 0)")
try:
    cursor.execute("ALTER TABLE users ADD COLUMN username TEXT")
except sqlite3.OperationalError:
    pass
conn.commit()

tables = {}
table_counter = 1

def save_user(user):
    if not user or user.is_bot:
        return
    uname = user.username.lower() if user.username else None
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (user.id,))
    if cursor.fetchone() is None:
        cursor.execute("INSERT INTO users VALUES (?, ?, ?, 0)", (user.id, uname, user.first_name))
    else:
        cursor.execute("UPDATE users SET username=?, name=? WHERE user_id=?", (uname, user.first_name, user.id))
    conn.commit()

def get_balance(user_id, name="Player", username=None):
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    if row is None:
        uname = username.lower() if username else None
        cursor.execute("INSERT INTO users VALUES (?, ?, ?, 0)", (user_id, uname, name))
        conn.commit()
        return 0
    return row[0]

def update_balance(user_id, amount, name="Player"):
    new_bal = max(0, get_balance(user_id, name) + amount)
    cursor.execute("UPDATE users SET balance=?, name=? WHERE user_id=?", (new_bal, name, user_id))
    conn.commit()
    return new_bal

def find_user(uname):
    cursor.execute("SELECT user_id, name FROM users WHERE username=?", (uname.lstrip("@").lower(),))
    return cursor.fetchone()

async def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    try:
        m = await context.bot.get_chat_member(update.effective_chat.id, user_id)
        return m.status in ["administrator", "creator"]
    except Exception:
        return False

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_user(u)
    await update.message.reply_text(f"👤 **{u.first_name}**\n💰 बैलेंस: **{get_balance(u.id, u.first_name, u.username)}**", parse_mode="Markdown")

async def check_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    save_user(update.effective_user)
    if update.message.reply_to_message:
        t = update.message.reply_to_message.from_user
        save_user(t)
        await update.message.reply_text(f"👤 **{t.first_name}** का बैलेंस: **{get_balance(t.id, t.first_name, t.username)}**", parse_mode="Markdown")
        return
    if context.args and context.args[0].startswith("@"):
        f = find_user(context.args[0])
        if f:
            await update.message.reply_text(f"👤 **{f[1]}** का बैलेंस: **{get_balance(f[0], f[1])}**", parse_mode="Markdown")
        else:
            await update.message.reply_text("❌ यूज़र रिकॉर्ड में नहीं है।")
        return
    u = update.effective_user
    await update.message.reply_text(f"👤 **{u.first_name}**\n💰 बैलेंस: **{get_balance(u.id, u.first_name, u.username)}**", parse_mode="Markdown")

def resolve_target(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.reply_to_message and context.args and context.args[0].isdigit():
        t = update.message.reply_to_message.from_user
        save_user(t)
        return t.id, t.first_name, int(context.args[0])
    if len(context.args) >= 2:
        amt = next((int(a) for a in context.args if a.isdigit()), None)
        u_arg = next((a for a in context.args if not a.isdigit()), None)
        if amt is None:
            return None, None, None
        for ent in (update.message.entities or []):
            if ent.type == "text_mention" and ent.user:
                save_user(ent.user)
                return ent.user.id, ent.user.first_name, amt
        if u_arg and u_arg.startswith("@"):
            f = find_user(u_arg)
            return (f[0], f[1], amt) if f else ("NOT_FOUND", u_arg, amt)
    return None, None, None

async def modify_bal(update: Update, context: ContextTypes.DEFAULT_TYPE, sign: int):
    if update.effective_chat.type == "private":
        return
    save_user(update.effective_user)
    if not await is_admin(update, context, update.effective_user.id):
        await update.message.reply_text("❌ सिर्फ एडमिन के लिए।")
        return
    tid, tname, amt = resolve_target(update, context)
    if tid == "NOT_FOUND":
        await update.message.reply_text(f"❌ **{tname}** का रिकॉर्ड नहीं मिला। मैसेज पर रिप्लाई करें।", parse_mode="Markdown")
        return
    if not tid or not amt or amt <= 0:
        await update.message.reply_text("⚠️ तरीका: रिप्लाई करके `/add 100` या `/minus 100`", parse_mode="Markdown")
        return
    nb = update_balance(tid, amt * sign, tname)
    act = "जोड़े गए" if sign > 0 else "काटे गए"
    await update.message.reply_text(f"✅ **{tname}** के खाते से **{amt}** {act}।\n💰 नया बैलेंस: **{nb}**", parse_mode="Markdown")

async def add_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await modify_bal(update, context, 1)

async def minus_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await modify_bal(update, context, -1)

async def handle_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global table_counter
    if not update.message or update.effective_chat.type == "private" or not update.message.text:
        return
    save_user(update.effective_user)
    if update.message.reply_to_message:
        save_user(update.message.reply_to_message.from_user)
    lines = [l.strip() for l in update.message.text.strip().splitlines() if l.strip()]
    if len(lines) < 3:
        return
    parts = lines[-1].split()
    if not parts or not parts[0].isdigit() or int(parts[0]) <= 0:
        return
    amount = int(parts[0])
    if not await is_admin(update, context, update.effective_user.id):
        return
    players = []
    for ent in (update.message.entities or []):
        if ent.type == "text_mention" and ent.user and not ent.user.is_bot:
            save_user(ent.user)
            if not any(p[0] == ent.user.id for p in players):
                players.append((ent.user.id, ent.user.first_name))
    for line in lines[:-1]:
        if len(players) >= 2:
            break
        for w in line.split():
            if w.startswith("@"):
                f = find_user(w)
                if f and not any(p[0] == f[0] for p in players):
                    players.append((f[0], f[1]))
                    break
    if len(players) < 2:
        m = await update.message.reply_text("❌ दोनों खिलाड़ियों का रिकॉर्ड नहीं मिला। पहले उनसे मैसेज करवाएं।")
        await asyncio.sleep(5)
        try:
            await m.delete()
        except Exception:
            pass
        return
    (p1_id, p1_name), (p2_id, p2_name) = players[0], players[1]
    b1, b2 = get_balance(p1_id, p1_name), get_balance(p2_id, p2_name)
    if b1 < amount or b2 < amount:
        low = p1_name if b1 < amount else p2_name
        await update.message.reply_text(f"❌ **{low}** के पास पर्याप्त बैलेंस नहीं है!", parse_mode="Markdown")
        return
    update_balance(p1_id, -amount, p1_name)
    update_balance(p2_id, -amount, p2_name)
    tid, prize = table_counter, amount * 2
    table_counter += 1
    tables[tid] = {"p1_id": p1_id, "p1_name": p1_name, "p2_id": p2_id, "p2_name": p2_name, "amount": amount, "prize": prize}
    kb = [[InlineKeyboardButton(f"🏆 {p1_name} Win", callback_data=f"win_{tid}_{p1_id}"), InlineKeyboardButton(f"🏆 {p2_name} Win", callback_data=f"win_{tid}_{p2_id}")], [InlineKeyboardButton("❌ Cancel Match", callback_data=f"cancel_{tid}")]]
    await update.message.reply_text(f"🔥 **मैच शुरू! (Table #{tid})**\n\n1️⃣ {p1_name} vs 2️⃣ {p2_name}\n🎮 गेम: {lines[-1]}\n💰 कुल प्राइज: **{prize}**\n\nगेम पूरा होने पर विजेता चुनें 👇", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not await is_admin(update, context, q.from_user.id):
        await q.answer("❌ सिर्फ एडमिन के लिए!", show_alert=True)
        return
    data = q.data.split("_")
    act, tid = data[0], int(data[1])
    if tid not in tables:
        await q.answer("⚠️ यह मैच पहले ही पूरा हो चुका है।", show_alert=True)
        return
    m = tables.pop(tid)
    if act == "win":
        wid = int(data[2])
        wname = m["p1_name"] if wid == m["p1_id"] else m["p2_name"]
        nb = update_balance(wid, m["prize"], wname)
        await q.answer(f"✅ {wname} विजेता!")
        await q.edit_message_text(f"🏆 **परिणाम (Table #{tid})**\n\n🎉 विजेता: **{wname}**\n💰 इनाम: **{m['prize']}** (नया बैलेंस: {nb})", parse_mode="Markdown")
    else:
        update_balance(m["p1_id"], m["amount"], m["p1_name"])
        update_balance(m["p2_id"], m["amount"], m["p2_name"])
        await q.answer("❌ मैच कैंसिल!")
        await q.edit_message_text(f"❌ **मैच कैंसिल (Table #{tid})**\n\nदोनों खिलाड़ियों के **{m['amount']}** पॉइंट्स वापस कर दिए गए हैं।", parse_mode="Markdown")

def main():
    if not BOT_TOKEN:
        logging.error("BOT_TOKEN नहीं मिला!")
        return
    Thread(target=run_web, daemon=True).start()
    app_bot = Application.builder().token(BOT_TOKEN).build()
    app_bot.add_handler(CommandHandler("start", start))
    app_bot.add_handler(CommandHandler(["bal", "balance"], check_bal))
