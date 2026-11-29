import asyncio
import logging
import os
import re
import sqlite3
from threading import Thread
from flask import Flask
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

logging.basicConfig(level=logging.INFO)
BOT_TOKEN = os.environ.get("BOT_TOKEN")

app = Flask(__name__)


@app.route("/")
def home():
    return "Bot is running!"


def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)


conn = sqlite3.connect("ludo.db", check_same_thread=False)
cur = conn.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS users (uid TEXT PRIMARY KEY, uname TEXT, bal INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS pins (cid TEXT PRIMARY KEY, mid INTEGER)")
conn.commit()

tables = {}
t_count = 1


async def del_msg(msg, sec=2):
    await asyncio.sleep(sec)
    try:
        await msg.delete()
    except Exception:
        pass


def get_user(uname):
    u = uname.lstrip("@").lower()
    cur.execute("SELECT uid, bal FROM users WHERE uname=?", (u,))
    r = cur.fetchone()
    if r:
        return r[0], f"@{u}", r[1]
    uid = f"u_{u}"
    cur.execute("INSERT INTO users VALUES (?, ?, 0)", (uid, u))
    conn.commit()
    return uid, f"@{u}", 0


def get_user_by_tg(user):
    uid = str(user.id)
    save_tg_user(user)
    disp = f"@{user.username}" if user.username else f"[{user.first_name}](tg://user?id={uid})"
    return uid, disp, get_bal(uid)


def save_tg_user(user):
    if not user or user.is_bot:
        return
    uid = str(user.id)
    u = user.username.lower() if user.username else None
    if u:
        cur.execute("SELECT uid, bal FROM users WHERE uname=? AND uid!=?", (u, uid))
        old = cur.fetchone()
        if old:
            cur.execute("DELETE FROM users WHERE uid=?", (old[0],))
            cur.execute("INSERT OR REPLACE INTO users VALUES (?, ?, ?)", (uid, u, old[1]))
            conn.commit()
            return
    cur.execute("SELECT bal FROM users WHERE uid=?", (uid,))
    if not cur.fetchone():
        cur.execute("INSERT INTO users VALUES (?, ?, 0)", (uid, u))
    else:
        cur.execute("UPDATE users SET uname=? WHERE uid=?", (u, uid))
    conn.commit()


def get_bal(uid):
    cur.execute("SELECT bal FROM users WHERE uid=?", (str(uid),))
    r = cur.fetchone()
    return r[0] if r else 0


def set_bal(uid, amt):
    nb = max(0, get_bal(uid) + amt)
    cur.execute("UPDATE users SET bal=? WHERE uid=?", (nb, str(uid)))
    conn.commit()
    return nb


async def is_admin(update, context, uid):
    if not str(uid).isdigit():
        return False
    try:
        m = await context.bot.get_chat_member(update.effective_chat.id, int(uid))
        return m.status in ("administrator", "creator")
    except Exception:
        return False


async def dm(context, uid, text):
    if str(uid).isdigit():
        try:
            await context.bot.send_message(int(uid), text, parse_mode="Markdown")
        except Exception:
            pass


async def update_pin(context, cid):
    cur.execute("SELECT uname, uid, bal FROM users WHERE bal > 0 ORDER BY bal DESC")
    rows = cur.fetchall()
    txt = "📌 लाइव बैलेंस और टेबल\n━━━━━━━━━━━━━━\n"
    if tables:
        txt += "🎮 चालू टेबल:\n"
        for k, v in tables.items():
            txt += f"• टेबल नंबर {k} : {v['p1n']} बनाम {v['p2n']} (₹{v['amt']})\n"
        txt += "━━━━━━━━━━━━━━\n"
    txt += "💰 बैलेंस लिस्ट:\n"
    if not rows:
        txt += "_अभी कोई बैलेंस नहीं है_\n"
    else:
        for u, uid, b in rows:
            name = f"@{u}" if u else f"[खिलाड़ी](tg://user?id={uid})"
            txt += f"• {name} : ₹{b}\n"

    cur.execute("SELECT mid FROM pins WHERE cid=?", (str(cid),))
    p = cur.fetchone()  
    𝆺𝅥⃝❤️‍🔥 ⃪ͥ͢ ᷟ•× 𝐑iya°‌🥀✘ᴅ:
if p:
        try:
            await context.bot.edit_message_text(txt, chat_id=cid, message_id=p, parse_mode="Markdown")
            return
        except Exception:
            pass
    try:
        m = await context.bot.send_message(cid, txt, parse_mode="Markdown")
        cur.execute("INSERT OR REPLACE INTO pins VALUES (?, ?)", (str(cid), m.message_id))
        conn.commit()
        await context.bot.pin_chat_message(cid, m.message_id, disable_notification=True)
    except Exception:
        pass


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_tg_user(u)
    if update.effective_chat.type != "private":
        asyncio.create_task(del_msg(update.message, 2))
    await update.message.reply_text(f"💰 आपका बैलेंस: ₹{get_bal(u.id)}", parse_mode="Markdown")


async def bal_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_tg_user(u)
    if update.effective_chat.type != "private":
        asyncio.create_task(del_msg(update.message, 2))
    args = context.args or []
    first_arg = args if args else ""
    if first_arg.startswith("@"):
        _, disp, b = get_user(first_arg)
        await update.message.reply_text(f"👤 {disp} का बैलेंस: ₹{b}", parse_mode="Markdown")
    elif update.message.reply_to_message:
        _, disp, b = get_user_by_tg(update.message.reply_to_message.from_user)
        await update.message.reply_text(f"👤 {disp} का बैलेंस: ₹{b}", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"💰 आपका बैलेंस: ₹{get_bal(u.id)}", parse_mode="Markdown")


async def add_minus(update: Update, context: ContextTypes.DEFAULT_TYPE, sign):
    if update.effective_chat.type == "private":
        return
    asyncio.create_task(del_msg(update.message, 2))
    if not await is_admin(update, context, update.effective_user.id):
        return

    args = context.args or []
    u_arg = next((a for a in args if a.startswith("@")), None)
    amt_arg = next((int(a) for a in args if a.isdigit()), None)
    if not amt_arg:
        return

    if u_arg:
        uid, disp, _ = get_user(u_arg)
    elif update.message.reply_to_message:
        uid, disp, _ = get_user_by_tg(update.message.reply_to_message.from_user)
    else:
        return

    nb = set_bal(uid, amt_arg * sign)
    word = "जोड़े गए" if sign > 0 else "काटे गए"
    await update.message.reply_text(f"✅ {disp} : ₹{amt_arg} {word} (नया बैलेंस: ₹{nb})", parse_mode="Markdown")
    await dm(context, uid, f"💰 आपके खाते में ₹{amt_arg} {word}।\nनया बैलेंस: ₹{nb}")
    await update_pin(context, update.effective_chat.id)


async def add_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await add_minus(update, context, 1)


async def minus_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await add_minus(update, context, -1)


async def new_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global t_count
    if not update.message or update.effective_chat.type == "private":
        return
    save_tg_user(update.effective_user)
    asyncio.create_task(del_msg(update.message, 2))

    raw_text = update.message.text
    body = re.sub(r"^/new(?:@\w+)?\b", "", raw_text, flags=re.IGNORECASE).strip()

    mentions = re.findall(r"@[A-Za-z0-9_]+", body)
    plist = []
    seen = set()
    for m_user in mentions:
        uid, disp, _ = get_user(m_user)
        if await is_admin(update, context, uid):
            err = await update.message.reply_text("❌ एडमिन का मैच नहीं लगेगा!")
            asyncio.create_task(del_msg(err, 3))
            return
        if uid not in seen:
            seen.add(uid)
            plist.append((uid, disp))

    if len(plist) < 2:
        err = await update.message.reply_text("❌ कृपया 2 खिलाड़ी और रकम लिखें! (जैसे: /new @user1 @user2 200 500++ no iphone)")
        asyncio.create_task(del_msg(err, 4))
        return

clean_body = re.sub(r"@[A-Za-z0-9_]+", "", body)
    clean_body = re.sub(r"(?i)\bplayer\s*\d*\s*:?", "", clean_body)
    clean_body = re.sub(r"(?i)\bamount\s*:?", "", clean_body)

    lines = [" ".join(line.split()) for line in clean_body.splitlines() if line.strip()]
    note_text = " ".join(lines).strip()

    m_amt = re.search(r"(\d+)", note_text)
    if not m_amt or int(m_amt.group(1)) <= 0:
        err = await update.message.reply_text("❌ कृपया सही रकम लिखें!")
        asyncio.create_task(del_msg(err, 3))
        return

    amt = int(m_amt.group(1))
    extra_msg = note_text[m_amt.end():].strip()

    p1, p1n = plist
    p2, p2n = plist

    if get_bal(p1) < amt or get_bal(p2) < amt:
        err = await update.message.reply_text("❌ खिलाड़ी का बैलेंस कम है!")
        asyncio.create_task(del_msg(err, 3))
        return

    set_bal(p1, -amt)
    set_bal(p2, -amt)
    tid = t_count
    t_count += 1

    win_profit = int(amt * 0.90)
    total_prize = amt + win_profit

    tables[tid] = {
        "p1": p1,
        "p1n": p1n,
        "p2": p2,
        "p2n": p2n,
        "amt": amt,
        "prize": total_prize,
        "profit": win_profit,
    }

    kb = [
        [
            InlineKeyboardButton("🏆 P1 जीता", callback_data=f"w|{tid}|{p1}"),
            InlineKeyboardButton("🏆 P2 जीता", callback_data=f"w|{tid}|{p2}"),
        ],
        [InlineKeyboardButton("❌ रद्द करें (CANCEL)", callback_data=f"c|{tid}")],
    ]

    amt_line = f"₹{amt} 🎲 {extra_msg}" if extra_msg else f"₹{amt} 🎲"

    msg_text = (
        f"टेबल नंबर {tid}\n\n"
        f"(1). {p1n}\n\n"
        f"(2). {p2n}\n\n"
        f"{amt_line}"
    )

    await update.message.reply_text(msg_text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
    await update_pin(context, update.effective_chat.id)


async def btn_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not await is_admin(update, context, q.from_user.id):
        await q.answer("❌ सिर्फ़ एडमिन ही यह बटन दबा सकते हैं!", show_alert=True)
        return

    await q.answer()
    parts = q.data.split("|")
    action = parts
    tid = int(parts)

    if tid not in tables:
        await q.edit_message_text("⚠️ यह टेबल पहले ही बंद हो चुकी है।")
        return

    t = tables.pop(tid)

    if action == "c":
        set_bal(t["p1"], t["amt"])
        set_bal(t["p2"], t["amt"])
        res_text = (
            f"टेबल नंबर {tid} — ❌ रद्द (CANCEL)\n\n"
            f"(1). {t['p1n']}\n"
            f"(2). {t['p2n']}\n\n"
            f"💰 दोनों खिलाड़ियों को ₹{t['amt']} वापस कर दिए गए हैं।"
        )
        await q.edit_message_text(res_text, parse_mode="Markdown")
        await dm(context, t["p1"], f"❌ टेबल नंबर {tid} रद्द हो गई है। आपके ₹{t['amt']} वापस मिल गए हैं।")
        await dm(context, t["p2"], f"❌ टेबल नंबर {tid} रद्द हो गई है। आपके ₹{t['amt']} वापस मिल गए हैं।")

    elif action == "w":
        winner_id = parts
        winner_name = t["p1n"] if winner_id == t["p1"] else t["p2n"]
        loser_name = t["p2n"] if winner_id == t["p1"] else t["p1n"]
        nb = set_bal(winner_id, t["prize"])

        res_text = (
            f"टेबल नंबर {tid} — परिणाम ✅\n\n"
            f"🏆 विजेता: {winner_name}\n"
            f"💔 हारने वाला: {loser_name}\n"
            f"💰 इनाम: ₹{t['prize']}"
        )
        await q.edit_message_text(res_text, parse_mode="Markdown")
        await dm(context, winner_id, f"🎉 बधाई हो! आप टेबल नंबर {tid} जीत गए हैं।\nइनाम: ₹{t['prize']}\nनया बैलेंस: ₹{nb}")

    await update_pin(context, update.effective_chat.id)


def main():
    if not BOT_TOKEN:
        logging.error("BOT_TOKEN missing! Render Environment Variables mein BOT_TOKEN set karein.")
        return

    Thread(target=run_web, daemon=True).start()

application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("bal", bal_cmd))
    application.add_handler(CommandHandler("add", add_cmd))
    application.add_handler(CommandHandler("minus", minus_cmd))
    application.add_handler(CommandHandler("new", new_cmd))
    application.add_handler(CallbackQueryHandler(btn_handler))

    logging.info("Bot started successfully...")
    application.run_polling(drop_pending_updates=True)


main()
