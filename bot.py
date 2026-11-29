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
    return "Bot 24/7 Chal Raha Hai!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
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
        uid_v, bal_v = r
        return uid_v, f"@{u}", bal_v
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
            old_uid, old_bal = old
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
    r = cur.fetchone()
    if r:
        (b_v,) = r
        return b_v
    return 0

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
    txt = "📌 **LIVE BALANCE & TABLES**\n━━━━━━━━━━━━━━\n"
    if tables:
        txt += "🎮 **चालू टेबल:**\n"
        for k, v in tables.items():
            txt += f"• **Table #{k}** : {v['p1n']} vs {v['p2n']} ({v['amt']})\n"
        txt += "━━━━━━━━━━━━━━\n"
    txt += "💰 **बैलेंस लिस्ट:**\n"
    if not rows:
        txt += "_अभी कोई बैलेंस नहीं है_\n"
    else:
        for u, uid, b in rows:
            name = f"@{u}" if u else f"[Player](tg://user?id={uid})"
            txt += f"• {name} : **{b}**\n"

    cur.execute("SELECT mid FROM pins WHERE cid=?", (str(cid),))
    p = cur.fetchone()
    if p:
        (mid_v,) = p
        try:
            await context.bot.edit_message_text(txt, chat_id=cid, message_id=mid_v, parse_mode="Markdown")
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
    await update.message.reply_text(f"💰 आपका बैलेंस: **{get_bal(u.id)}**", parse_mode="Markdown")

async def bal_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_tg_user(u)
    if update.effective_chat.type != "private":
        asyncio.create_task(del_msg(update.message, 2))
    args = context.args or []
    first_arg = next(iter(args), "")
    if first_arg.startswith("@"):
        _, disp, b = get_user(first_arg)
        await update.message.reply_text(f"👤 {disp} का बैलेंस: **{b}**", parse_mode="Markdown")
    elif update.message.reply_to_message:
        _, disp, b = get_user_by_tg(update.message.reply_to_message.from_user)
        await update.message.reply_text(f"👤 {disp} का बैलेंस: **{b}**", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"💰 आपका बैलेंस: **{get_bal(u.id)}**", parse_mode="Markdown")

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
    await update.message.reply_text(f"✅ {disp} : {amt_arg} {word} (नया: **{nb}**)", parse_mode="Markdown")
    await dm(context, uid, f"💰 आपके खाते में **{amt_arg}** {word}।\nनया बैलेंस: **{nb}**")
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
        err = await update.message.reply_text("❌ कृपया 2 प्लेयर और रकम लिखें! (जैसे: /new @user1 @user2 100 full)")
        asyncio.create_task(del_msg(err, 4))
        return

    clean_body = re.sub(r"@[A-Za-z0-9_]+", "", body)
    clean_body = re.sub(r"(?i)\bplayer\s*\d*\s*:?", "", clean_body)
    clean_body = re.sub(r"(?i)\bamount\s*:?", "", clean_body)

    lines = [" ".join(line.split()) for line in clean_body.splitlines() if line.strip()]
    note_text = "\n".join(lines).strip()

    m_amt = re.search(r"(\d+)", note_text)
    if not m_amt:
        err = await update.message.reply_text("❌ कृपया सही रकम लिखें!")
        asyncio.create_task(del_msg(err, 3))
        return

    amt = int(m_amt.group(1))
    if amt <= 0:
        err = await update.message.reply_text("❌ कृपया सही रकम लिखें!")
        asyncio.create_task(del_msg(err, 3))
        return

    it = iter(plist)
    p1, p1n = next(it)
    p2, p2n = next(it)

    if get_bal(p1) < amt or get_bal(p2) < amt:
        err = await update.message.reply_text("❌ प्लेयर का बैलेंस कम है!")
        asyncio.create_task(del_msg(err, 3))
        return

    set_bal(p1, -amt)
    set_bal(p2, -amt)
    tid = t_count
    t_count += 1

    win_profit = int(amt * 0.90)
    total_prize = amt + win_profit

    tables[tid] = {"p1": p1, "p1n": p1n, "p2": p2, "p2n": p2n, "amt": amt, "prize": total_prize, "profit": win_profit}

    kb = [
        [
            InlineKeyboardButton("🏆 Player 1 Win", callback_data=f"w|{tid}|{p1}"),
            InlineKeyboardButton("🏆 Player 2 Win", callback_data=f"w|{tid}|{p2}")
        ],
        [InlineKeyboardButton("❌ Cancel Match (एडमिन)", callback_data=f"c|{tid}")]
    ]

    msg_text = (
        f"🔥 **मैच शुरू हो गया है! (Table #{tid})**\n\n"
        f"1️⃣ {p1n} vs 2️⃣ {p2n}\n"
        f"📝 **डिटेल्स:** {note_text}\n"
        f"💰 कुल प्राइज: **{total_prize}** ({amt} + {win_profit} Win)\n\n"
        f"गेम पूरा होने के बाद एडमिन विजेता चुनें 👇"
    )

    await update.message.reply_text(msg_text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
    await update_pin(context, update.effective_chat.id)

async def btn_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    is_adm = await is_admin(update, context, q.from_user.id)
    if is_adm:
        parts = q.data.split("|")
        it = iter(parts)
        act = next(it, "")
        tid = int(next(it, "0"))
        wid = next(it, "")
        if tid in tables:
            t = tables.pop(tid)
            if act == "w":
                wn = t["p1n"] if wid == t["p1"] else t["p2n"]
                lid = t["p2"] if wid == t["p1"] else t["p1"]
                nb = set_bal(wid, t["prize"])
                await q.answer(f"✅ {wn} विजेता!")
                await q.edit_message_text(f"🏆 **परिणाम (Table #{tid})**\n\n🎉 विजेता: {wn}\n💰 इनाम: **{t['prize']}** ({t['amt']} + {t['profit']} Win)\n💳 नया बैलेंस: **{nb}**", parse_mode="Markdown")
                await dm(context, wid, f"🎉 बधाई हो! आप **Table #{tid}** जीत गए!\n💰 आपके खाते में **{t['prize']}** ({t['amt']} + {t['profit']} Win) जोड़े गए।\n💳 नया बैलेंस: **{nb}**")
                await dm(context, lid, f"😔 आप **Table #{tid}** हार गए।\n💳 वर्तमान बैलेंस: **{get_bal(lid)}**")
            else:
                b1 = set_bal(t["p1"], t["amt"])
                b2 = set_bal(t["p2"], t["amt"])
                await q.answer("❌ मैच कैंसिल!")
                await q.edit_message_text(f"❌ **मैच कैंसिल (Table #{tid})**\n\n1️⃣ {t['p1n']} और 2️⃣ {t['p2n']} के **{t['amt']}** वापस कर दिए गए।", parse_mode="Markdown")
                await dm(context, t["p1"], f"❌ **Table #{tid}** कैंसिल हो गई। आपके **{t['amt']}** वापस कर दिए गए हैं।\n💳 नया बैलेंस: **{b1}**")
                await dm(context, t["p2"], f"❌ **Table #{tid}** कैंसिल हो गई। आपके **{t['amt']}** वापस कर दिए गए हैं।\n💳 नया बैलेंस: **{b2}**")
            await update_pin(context, q.message.chat_id)
        else:
            await q.answer("⚠️ यह मैच पहले ही पूरा हो चुका है।", show_alert=True)
    else:
        await q.answer("❌ सिर्फ एडमिन के लिए!", show_alert=True)

if __name__ == "__main__":
    Thread(target=run_web, daemon=True).start()
    bot_app = Application.builder().token(BOT_TOKEN).build()
    bot_app.add_handler(CommandHandler("start", start))
    bot_app.add_handler(CommandHandler("bal", bal_cmd))
    bot_app.add_handler(CommandHandler("add", add_cmd))
    bot_app.add_handler(CommandHandler("minus", minus_cmd))
    bot_app.add_handler(CommandHandler("new", new_cmd))
    bot_app.add_handler(CallbackQueryHandler(btn_handler))
    bot_app.run_polling(drop_pending_updates=True)
