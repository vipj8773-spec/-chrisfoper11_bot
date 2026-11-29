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
