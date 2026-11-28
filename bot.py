import asyncio
import logging
import os
import re
import sqlite3
from threading import Thread
from flask import Flask
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

logging.basicConfig(level=logging.INFO)
BOT_TOKEN = os.environ.get("BOT_TOKEN")
app = Flask(__name__)

@app.route("/")
def home():
    return "OK"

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

async def del_msg(msg, sec=3):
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
            txt += f"• **Table #{k}**: {v['p1n']} vs {v['p2n']} ({v['amt']})\n"
        txt += "━━━━━━━━━━━━━━\n"
    txt += "💰 **बैलेंस लिस्ट:**\n"
    if not rows:
        txt += "_कोई बैलेंस नहीं_\n"
    else:
        for u, uid, b in rows:
            name = f"@{u}" if u else uid
            txt += f"• {name} : **{b}**\n"

    cur.execute("SELECT mid FROM pins WHERE cid=?", (str(cid),))
    p = cur.fetchone()
    if p:
        try:
            await context.bot.edit_message_text(txt, chat_id=cid, message_id=p[0], parse_mode="Markdown")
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
    m = await update.message.reply_text(f"💰 आपका बैलेंस: **{get_bal(u.id)}**", parse_mode="Markdown")
    if update.effective_chat.type != "private":
        asyncio.create_task(del_msg(update.message, 2))
        asyncio.create_task(del_msg(m, 5))

async def bal_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_tg_user(u)
    if context.args and context.args[0].startswith("@"):
        _, disp, b = get_user(context.args[0])
        m = await update.message.reply_text(f"👤 **{disp}** का बैलेंस: **{b}**", parse_mode="Markdown")
    else:
        m = await update.message.reply_text(f"💰 आपका बैलेंस: **{get_bal(u.id)}**", parse_mode="Markdown")
    if update.effective_chat.type != "private":
        asyncio.create_task(del_msg(update.message, 2))
        asyncio.create_task(del_msg(m, 5))

async def add_minus(update: Update, context: ContextTypes.DEFAULT_TYPE, sign):
    if update.effective_chat.type == "private":
        return
    asyncio.create_task(del_msg(update.message, 2))
    if not await is_admin(update, context, update.effective_user.id):
        return
    if len(context.args) < 2:
        return
    u_arg = next((a for a in context.args if a.startswith("@")), None)
    amt_arg = next((int(a) for a in context.args if a.isdigit()), None)
    if not u_arg or not amt_arg:
        return
    uid, disp, _ = get_user(u_arg)
    nb = set_bal(uid, amt_arg * sign)
    word = "जोड़े गए" if sign > 0 else "काटे गए"
    m = await update.message.reply_text(f"✅ **{disp}**: {amt_arg} {word} (नया: **{nb}**)", parse_mode="Markdown")
    asyncio.create_task(del_msg(m, 4))
    await dm(context, uid, f"💰 आपके खाते में **{amt_arg}** {word}। नया बैलेंस: **{nb}**")
    await update_pin(context, update.effective_chat.id)

async def add_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await add_minus(update, context, 1)

async def minus_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await add_minus(update, context, -1)

async def msg_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global t_count
    if not update.message or update.effective_chat.type == "private" or not update.message.text:
        return
    save_tg_user(update.effective_user)
    lines = [x.strip() for x in update.message.text.splitlines() if x.strip()]
    if len(lines) < 3:
        return
    m_num = re.match(r"^(\d+)", lines[-1])
    if not m_num:
        return
    amt = int(m_num.group(1))
    if amt <= 0:
        return

    asyncio.create_task(del_msg(update.message, 2))
    plist = []
    for ln in lines[:-1]:
        for w in ln.split():
            if w.startswith("@"):
                uid, disp, _ = get_user(w)
                if await is_admin(update, context, uid):
                    err = await update.message.reply_text("❌ एडमिन के साथ मैच नहीं लगेगा!")
                    asyncio.create_task(del_msg(err, 3))
                    return
                if not any(p[0] == uid for p in plist):
                    plist.append((uid, disp))
                break

    if len(plist) < 2:
        return

    (p1, p1n), (p2, p2n) = plist[0], plist[1]
    if get_bal(p1) < amt or get_bal(p2) < amt:
        err = await update.message.reply_text("❌ बैलेंस कम है!")
        asyncio.create_task(del_msg(err, 3))
        return

    set_bal(p1, -amt)
    set_bal(p2, -amt)
    tid = t_count
    t_count += 1
    prize = int((amt * 2) * 0.90)

    tables[tid] = {"p1": p1, "p1n": p1n, "p2": p2, "p2n": p2n, "amt": amt, "prize": prize}
    kb = [
        [InlineKeyboardButton(f"🏆 {p1n} Win", callback_data=f"w_{tid}_{p1}"),
         InlineKeyboardButton(f"🏆 {p2n} Win", callback_data=f"w_{tid}_{p2}")],
        [InlineKeyboardButton("❌ Cancel Match", callback_data=f"c_{tid}")]
    ]
    await update.message.reply_text(
        f"🔥 **मैच शुरू! (Table #{tid})**\n\n1️⃣ {p1n} vs 2️⃣ {p2n}\n🎮 गेम: {lines[-1]}\n💰 प्राइज: **{prize}** (10% कट)",
        reply_markup=InlineKeyboardMarkup(kb),
        parse_mode="Markdown"
    )
    await update_pin(context, update.effective_chat.id)

async def btn_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not await is_admin(update, context, q.from_user.id):
        await q.answer("❌ सिर्फ एडमिन के लिए!", show_alert=True)
        return
    parts = q.data.split("_")
    tid = int(parts[1])
    if tid not in tables:
        await q.answer("⚠️ मैच पूरा हो चुका है।", show_alert=True)
        return
    t = tables.pop(tid)
    if parts[0] == "w":
        wid = "_".join(parts[2:])
        wn = t["p1n"] if wid == t["p1"] else t["p2n"]
        lid = t["p2"] if wid == t["p1"] else t["p1"]
        nb = set_bal(wid, t["prize"])
        await q.answer(f"✅ {wn} Win!")
        await q.edit_message_text(f"🏆 **परिणाम (Table #{tid})**\n\n🎉 विजेता: **{wn}**\n💰 इनाम: **{t['prize']}** (नया बैलेंस: {nb})", parse_mode="Markdown")
        await dm(context, wid, f"🎉 आप **Table #{tid}** जीत गए! इनाम: **+{t['prize']}** (बैलेंस: **{nb}**)")
        await dm(context, lid, f"😔 आप **Table #{tid}** हार गए। बैलेंस: **{get_bal(lid)}**")
    else:
        b1 = set_bal(t["p1"], t["amt"])
        b2 = set_bal(t["p2"], t["amt"])
        await q.answer("❌ Cancel!")
        await q.edit_message_text(f"❌ **मैच कैंसिल (Table #{tid})**\n\nदोनों के **{t['amt']}** वापस कर दिए गए।", parse_mode="Markdown")
        await dm(context, t["p1"], f"❌ **Table #{tid}** कैंसिल। आपके **{t['amt']}** वापस आ गए। (बैलेंस: **{b1}**)")
        await dm(context, t["p2"], f"❌ **Table #{tid}** कैंसिल। आपके **{t['amt']}** वापस आ गए। (बैलेंस: **{b2}**)")
    await update_pin(context, q.message.chat.id)

def main():
    if not BOT_TOKEN:
        print("ERROR: BOT_TOKEN MISSING")
        return
    Thread(target=run_web, daemon=True).start()
