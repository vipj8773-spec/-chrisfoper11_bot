import asyncio
import html
import logging
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from threading import Thread
from flask import Flask
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

logging.basicConfig(level=logging.INFO)
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()

app = Flask(__name__)


@app.route("/")
def home():
    return "Bot is running!"


def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port, use_reloader=False)


conn = sqlite3.connect("ludo.db", check_same_thread=False)
cur = conn.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS users (uid TEXT PRIMARY KEY, uname TEXT, bal INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
conn.commit()

IST = timezone(timedelta(hours=5, minutes=30))

tables = {}
t_count = 0
daily_commission = 0


def get_meta(key, default="0"):
    cur.execute("SELECT v FROM meta WHERE k=?", (key,))
    row = cur.fetchone()
    return row[0] if row else default


def set_meta(key, val):
    cur.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, str(val)))
    conn.commit()


def get_cycle_date():
    now_ist = datetime.now(IST)
    adjusted = now_ist - timedelta(hours=7)
    return adjusted.strftime("%Y-%m-%d")


def check_and_reset_daily():
    global t_count, daily_commission
    today_cycle = get_cycle_date()
    last_date = get_meta("last_reset_date", "")

    if last_date != today_cycle:
        t_count = 0
        daily_commission = 0
        set_meta("last_reset_date", today_cycle)
        set_meta("t_count", 0)
        set_meta("daily_commission", 0)
        logging.info(f"New cycle started ({today_cycle}) - Table reset to 1")
    else:
        t_count = int(get_meta("t_count", "0"))
        daily_commission = int(get_meta("daily_commission", "0"))


async def del_msg(msg, sec=2):
    await asyncio.sleep(sec)
    try:
        await msg.delete()
    except Exception:
        pass


def get_user(uname):
    u = uname.lstrip("@").lower()
    cur.execute("SELECT uid, bal FROM users WHERE uname=?", (u,))
    row = cur.fetchone()
    if row:
        found_uid, found_bal = row
        return found_uid, f"@{u}", found_bal
    uid = f"u_{u}"
    cur.execute("INSERT INTO users VALUES (?, ?, 0)", (uid, u))
    conn.commit()
    return uid, f"@{u}", 0


def get_user_by_tg(user):
    uid = str(user.id)
    save_tg_user(user)
    if user.username:
        disp = f"@{user.username}"
    else:
        safe_name = html.escape(user.first_name or "Player")
        disp = f'<a href="tg://user?id={uid}">{safe_name}</a>'
    return uid, disp, get_bal(uid)


def save_tg_user(user):
    if not user or user.is_bot:
        return
    uid = str(user.id)
    u = user.username.lower() if user.username else None
    if u:
        cur.execute("SELECT uid, bal FROM users WHERE uname=? AND uid!=?", (u, uid))
        old_row = cur.fetchone()
        if old_row:
            old_uid, old_bal = old_row
            cur.execute("DELETE FROM users WHERE uid=?", (old_uid,))
            cur.execute("INSERT OR REPLACE INTO users VALUES (?, ?, ?)", (uid, u, old_bal))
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
    row = cur.fetchone()
    if row:
        (val,) = row
        return val
    return 0


def get_total_users_bal():
    cur.execute("SELECT SUM(bal) FROM users WHERE bal > 0")
    row = cur.fetchone()
    return row[0] if row and row[0] else 0


def set_bal(uid, amt):
    nb = max(0, get_bal(uid) + amt)
    cur.execute("UPDATE users SET bal=? WHERE uid=?", (nb, str(uid)))
    conn.commit()
    return nb


async def is_admin(update, context, uid):
    if str(uid) == "1087968824":
        return True
    if not str(uid).isdigit():
        return False
    if update.effective_chat.type == "private":
        return False
    try:
        m = await context.bot.get_chat_member(update.effective_chat.id, int(uid))
        return m.status in ("administrator", "creator")
    except Exception:
        return False


async def dm(context, uid, text):
    if str(uid).isdigit():
        try:
            await context.bot.send_message(int(uid), text, parse_mode="HTML")
        except Exception:
            pass


async def pin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or update.effective_chat.type == "private":
        return
    if not await is_admin(update, context, update.effective_user.id):
        return

    asyncio.create_task(del_msg(update.message, 2))
    cid = update.effective_chat.id

    cur.execute("SELECT uname, uid, bal FROM users WHERE bal > 0 ORDER BY bal DESC")
    rows = cur.fetchall()

    txt = "💰 <b>बैलेंस लिस्ट:</b>\n━━━━━━━━━━━━━━\n"
    if not rows:
        txt += "<i>अभी कोई बैलेंस नहीं है</i>\n"
    else:
        for u, uid, b in rows:
            name = f"@{html.escape(u)}" if u else f'<a href="tg://user?id={uid}">खिलाड़ी</a>'
            txt += f"• {name} : ₹{b}\n"

    try:
        m = await context.bot.send_message(cid, txt, parse_mode="HTML")
        await context.bot.pin_chat_message(cid, m.message_id, disable_notification=True)
    except Exception as e:
        logging.error(f"Pin Error: {e}")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_tg_user(u)
    check_and_reset_daily()

    if update.effective_chat.type == "private":
        total_bal = get_total_users_bal()
        msg = (
            f"Balance = ₹{total_bal}\n\n"
            f"Table nomber = {t_count}\n\n"
            f"Kamishan = ₹{daily_commission}"
        )
        await update.message.reply_text(msg)
        return

    asyncio.create_task(del_msg(update.message, 2))
    await update.message.reply_text(f"💰 आपका बैलेंस: ₹{get_bal(u.id)}", parse_mode="HTML")


async def bal_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_tg_user(u)
    check_and_reset_daily()

    if update.effective_chat.type == "private":
        total_bal = get_total_users_bal()
        msg = (
            f"Balance = ₹{total_bal}\n\n"
            f"Table nomber = {t_count}\n\n"
            f"Kamishan = ₹{daily_commission}"
        )
        await update.message.reply_text(msg)
        return

    asyncio.create_task(del_msg(update.message, 2))
    args = context.args or []
    first_arg = next(iter(args), "")
    if first_arg.startswith("@"):
        _, disp, b = get_user(first_arg)
        await update.message.reply_text(f"👤 {disp} का बैलेंस: ₹{b}", parse_mode="HTML")
    elif update.message.reply_to_message:
        _, disp, b = get_user_by_tg(update.message.reply_to_message.from_user)
        await update.message.reply_text(f"👤 {disp} का बैलेंस: ₹{b}", parse_mode="HTML")
    else:
        await update.message.reply_text(f"💰 आपका बैलेंस: ₹{get_bal(u.id)}", parse_mode="HTML")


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
    await update.message.reply_text(f"✅ {disp} : ₹{amt_arg} {word} (नया बैलेंस: ₹{nb})", parse_mode="HTML")
    await dm(context, uid, f"💰 आपके खाते में ₹{amt_arg} {word}।\nनया बैलेंस: ₹{nb}")


async def add_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await add_minus(update, context, 1)


async def minus_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await add_minus(update, context, -1)


async def new_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global t_count
    if not update.message or update.effective_chat.type == "private":
        return
    if not await is_admin(update, context, update.effective_user.id):
        return
    save_tg_user(update.effective_user)
    asyncio.create_task(del_msg(update.message, 2))

    check_and_reset_daily()

    raw_text = update.message.text
    body = re.sub(r"^/(?:new|table)(?:@\w+)?\b", "", raw_text, flags=re.IGNORECASE).strip()

    m_tid = re.match(r"^(\d+)\b", body)
    if m_tid:
        tid = int(m_tid.group(1))
        body = body[m_tid.end():].strip()
        if tid > t_count:
            t_count = tid
    else:
        t_count += 1
        tid = t_count

    set_meta("t_count", t_count)

    mentions = re.findall(r"@[A-Za-z0-9_]+", body)
    plist = []
    seen = set()
    for m_user in mentions:
        uid, disp, _ = get_user(m_user)
        if await is_admin(update, context, uid):
            err = await update.message.reply_text("❌ एडमिन की टेबल नहीं लग सकती।")
            asyncio.create_task(del_msg(err, 5))
            return
        if uid not in seen:
            seen.add(uid)
            plist.append((uid, disp))

    if len(plist) < 2:
        err = await update.message.reply_text("❌ सही फॉर्मेट: /new @Player1 @Player2 100 full")
        asyncio.create_task(del_msg(err, 5))
        return

    clean_body = re.sub(r"@[A-Za-z0-9_]+", "", body).strip()
    amt_match = re.search(r"\d+", clean_body)
    if not amt_match:
        return
    amt = int(amt_match.group(0))

    p1_uid, p1_disp = plist[0]
    p2_uid, p2_disp = plist[1]

    set_bal(p1_uid, -amt)
    set_bal(p2_uid, -amt)

    tables[tid] = {
        "p1_uid": p1_uid,
        "p1_disp": p1_disp,
        "p2_uid": p2_uid,
        "p2_disp": p2_disp,
        "amt": amt,
        "status": "open"
    }

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("#win1", callback_data=f"win1_{tid}"),
            InlineKeyboardButton("#win2", callback_data=f"win2_{tid}"),
            InlineKeyboardButton("Cancel ❌", callback_data=f"cancel_{tid}")
        ]
    ])

    text = (
        f"Table No: {tid}\n"
        f"Player 1: {p1_disp}\n"
        f"Player 2: {p2_disp}\n"
        f"Amount: {amt}"
    )

    sent = await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=text,
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    try:
        await context.bot.pin_chat_message(update.effective_chat.id, sent.message_id, disable_notification=True)
    except Exception:
        pass


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global daily_commission
    query = update.callback_query
    if not await is_admin(update, context, query.from_user.id):
        await query.answer()
        return

    action, tid_str = query.data.split("_", 1)
    tid = int(tid_str)

    if tid not in tables or tables[tid]["status"] != "open":
        await query.answer()
        return

    t = tables[tid]
    amt = t["amt"]
    p1_disp = t["p1_disp"]
    p2_disp = t["p2_disp"]
    header = f"Table No: {tid}"

    if action == "win1":
        t["status"] = "win1"
        p1_disp = f"✅ {p1_disp}"
        comm = int(amt * 0.10)
        set_bal(t["p1_uid"], (amt * 2) - comm)
        daily_commission += comm
        set_meta("daily_commission", daily_commission)
    elif action == "win2":
        t["status"] = "win2"
        p2_disp = f"✅ {p2_disp}"
        comm = int(amt * 0.10)
        set_bal(t["p2_uid"], (amt * 2) - comm)
        daily_commission += comm
        set_meta("daily_commission", daily_commission)
    elif action == "cancel":
        t["status"] = "cancel"
        header = f"❌ Table No: {tid}"
        set_bal(t["p1_uid"], amt)
        set_bal(t["p2_uid"], amt)

    new_text = (
        f"{header}\n"
        f"Player 1: {p1_disp}\n"
        f"Player 2: {p2_disp}\n"
        f"Amount: {amt}"
    )

    await query.edit_message_text(text=new_text, parse_mode="HTML")
    try:
        await context.bot.unpin_chat_message(query.message.chat.id, query.message.message_id)
    except Exception:
        pass
    await query.answer()


def main():
    Thread(target=run_web, daemon=True).start()
    application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("bal", bal_cmd))
    application.add_handler(CommandHandler("add", add_cmd))
    application.add_handler(CommandHandler("minus", minus_cmd))
    application.add_handler(CommandHandler("pin", pin_cmd))
    application.add_handler(CommandHandler(["new", "table"], new_cmd))
    application.add_handler(CallbackQueryHandler(button_callback))
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
