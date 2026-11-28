import asyncio
import logging
import os
import re
import sqlite3
from threading import Thread
from flask import Flask
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
BOT_TOKEN = os.environ.get("BOT_TOKEN")
app = Flask(__name__)


@app.route("/")
def home():
  return "Ludo Bot Alive!"


def run_web():
  app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))


conn = sqlite3.connect("ludo_bot.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute(
    "CREATE TABLE IF NOT EXISTS users (user_id TEXT PRIMARY KEY, username TEXT,"
    " name TEXT, balance INTEGER DEFAULT 0)"
)
cursor.execute(
    "CREATE TABLE IF NOT EXISTS settings (chat_id TEXT PRIMARY KEY, pin_msg_id"
    " INTEGER)"
)
conn.commit()

tables = {}
table_counter = 1


async def auto_del(msg, delay=3):
  await asyncio.sleep(delay)
  try:
    await msg.delete()
  except Exception:
    pass


def save_user(user):
  if not user or user.is_bot:
    return
  uid = str(user.id)
  uname = user.username.lower() if user.username else None
  if uname:
    cursor.execute(
        "SELECT user_id, balance FROM users WHERE username=? AND user_id != ?",
        (uname, uid),
    )
    old_row = cursor.fetchone()
    if old_row:
      old_id, old_bal = old_row
      cursor.execute("DELETE FROM users WHERE user_id=?", (old_id,))
      cursor.execute(
          "INSERT OR REPLACE INTO users VALUES (?, ?, ?, ?)",
          (uid, uname, user.first_name, old_bal),
      )
      conn.commit()
      return

  cursor.execute("SELECT balance FROM users WHERE user_id=?", (uid,))
  if cursor.fetchone() is None:
    cursor.execute(
        "INSERT INTO users VALUES (?, ?, ?, 0)", (uid, uname, user.first_name)
    )
  else:
    cursor.execute(
        "UPDATE users SET username=?, name=? WHERE user_id=?",
        (uname, user.first_name, uid),
    )
  conn.commit()


def get_or_create_by_username(uname):
  clean_u = uname.lstrip("@").lower()
  cursor.execute(
      "SELECT user_id, name, balance FROM users WHERE username=?", (clean_u,)
  )
  row = cursor.fetchone()
  if row:
    disp = f"@{clean_u}"
    return row, disp, row
  temp_id = f"user_{clean_u}"
  disp = f"@{clean_u}"
  cursor.execute(
      "INSERT INTO users VALUES (?, ?, ?, 0)", (temp_id, clean_u, disp)
  )
  conn.commit()
  return temp_id, disp, 0


def get_balance(user_id):
  cursor.execute("SELECT balance FROM users WHERE user_id=?", (str(user_id),))
  row = cursor.fetchone()
  return row if row else 0


def update_balance(user_id, amount):
  uid = str(user_id)
  new_bal = max(0, get_balance(uid) + amount)
  cursor.execute("UPDATE users SET balance=? WHERE user_id=?", (new_bal, uid))
  conn.commit()
  return new_bal


async def is_admin(
    update: Update, context: ContextTypes.DEFAULT_TYPE, user_id
):
  try:
    uid_int = int(user_id)
    m = await context.bot.get_chat_member(update.effective_chat.id, uid_int)
    return m.status in ["administrator", "creator"]
  except Exception:
    return False


async def notify_dm(context: ContextTypes.DEFAULT_TYPE, user_id, text):
  if str(user_id).isdigit():
    try:
      await context.bot.send_message(
          chat_id=int(user_id), text=text, parse_mode="Markdown"
      )
    except Exception:
      pass


# एक ही पिन मैसेज में सभी का बैलेंस + चालू टेबल नंबर अपडेट करने का फंक्शन
async def update_pinned_board(context: ContextTypes.DEFAULT_TYPE, chat_id):
  cursor.execute(
      "SELECT username, name, balance FROM users WHERE balance > 0 ORDER BY"
      " balance DESC"
  )
  rows = cursor.fetchall()

  text = "📌 **LIVE BALANCE & ACTIVE TABLES**\n"
  text += "━━━━━━━━━━━━━━━━━━\n"

  if tables:
    text += "🎮 **चालू टेबल (Active Tables):**\n"
    for tid, t in tables.items():
      text += (
          f"• **Table #{tid}**: {t['p1_disp']} vs {t['p2_disp']}"
          f" ({t['amount']})\n"
      )
    text += "━━━━━━━━━━━━━━━━━━\n"

  text += "💰 **खिलाड़ियों का बैलेंस:**\n"
  if not rows:
    text += "_अभी किसी के खाते में बैलेंस नहीं है।_\n"
  else:
    for uname, name, bal in rows:
      label = f"@{uname}" if uname else name
      text += f"• {label} : **{bal}**\n"

  cursor.execute(
      "SELECT pin_msg_id FROM settings WHERE chat_id=?", (str(chat_id),)
  )
  res = cursor.fetchone()

  if res and res:
    try:
      await context.bot.edit_message_text(
          chat_id=chat_id,
          message_id=res,
          text=text,
          parse_mode="Markdown",
      )
      return
    except Exception:
      pass

  try:
    msg = await context.bot.send_message(
        chat_id=chat_id, text=text, parse_mode="Markdown"
    )
    cursor.execute(
        "INSERT OR REPLACE INTO settings VALUES (?, ?)",
        (str(chat_id), msg.message_id),
    )
    conn.commit()
    await context.bot.pin_chat_message(
        chat_id=chat_id, message_id=msg.message_id, disable_notification=True
    )
  except Exception:
    pass


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
  u = update.effective_user
  save_user(u)
  bal = get_balance(u.id)
  msg = await update.message.reply_text(
      f"👤 **{u.first_name}**\n💰 आपका बैलेंस: **{bal}**", parse_mode="Markdown"
  )
  if update.effective_chat.type != "private":
    asyncio.create_task(auto_del(update.message, 2))
    asyncio.create_task(auto_del(msg, 5))


async def check_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
  u = update.effective_user
  save_user(u)
  is_group = update.effective_chat.type != "private"

  if update.message.reply_to_message:
    t = update.message.reply_to_message.from_user
    save_user(t)
    msg = await update.message.reply_text(
        f"👤 **{t.first_name}** का बैलेंस: **{get_balance(t.id)}**",
        parse_mode="Markdown",
    )
  elif context.args and context.args.startswith("@"):
    tid, tdisp, tbal = get_or_create_by_username(context.args)
    msg = await update.message.reply_text(
        f"👤 **{tdisp}** का बैलेंस: **{tbal}**", parse_mode="Markdown"
    )
  else:
    msg = await update.message.reply_text(
        f"👤 **{u.first_name}**\n💰 आपका बैलेंस: **{get_balance(u.id)}**",
        parse_mode="Markdown",
    )

  if is_group:
    asyncio.create_task(auto_del(update.message, 2))
    asyncio.create_task(auto_del(msg, 5))


async def modify_bal(
    update: Update, context: ContextTypes.DEFAULT_TYPE, sign: int
):
  if update.effective_chat.type == "private":
    return
  asyncio.create_task(auto_del(update.message, 2))

  if not await is_admin(update, context, update.effective_user.id):
    m = await update.message.reply_text("❌ सिर्फ एडमिन के लिए।")
    asyncio.create_task(auto_del(m, 3))
    return

  tid, tdisp, amt = None, None, None
  if (
      update.message.reply_to_message
      and context.args
      and context.args.isdigit()
  ):
    t = update.message.reply_to_message.from_user
    save_user(t)
    tid = str(t.id)
    tdisp = f"@{t.username}" if t.username else t.first_name
    amt = int(context.args)
  elif len(context.args) >= 2:
    amt = next((int(a) for a in context.args if a.isdigit()), None)
    u_arg = next((a for a in context.args if not a.isdigit()), None)
    if amt and u_arg and u_arg.startswith("@"):
      tid, tdisp, _ = get_or_create_by_username(u_arg)

  if not tid or not amt or amt <= 0:
    m = await update.message.reply_text(
        "⚠️ तरीका: `/add @username 100` या `/minus @username 100`",
        parse_mode="Markdown",
    )
    asyncio.create_task(auto_del(m, 4))
    return

  nb = update_balance(tid, amt * sign)
  act = "जोड़े गए" if sign > 0 else "काटे गए"
  m = await update.message.reply_text(
      f"✅ **{tdisp}** के खाते में **{amt}** {act}। (नया बैलेंस: **{nb}**)",
      parse_mode="Markdown",
  )
  asyncio.create_task(auto_del(m, 4))
  await notify_dm(
      context,
      tid,
      f"💰 आपके खाते में **{amt}** {act} हैं।\nनया बैलेंस: **{nb}**",
  )
  await update_pinned_board(context, update.effective_chat.id)


async def add_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
  await modify_bal(update, context, 1)


async def minus_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
  await modify_bal(update, context, -1)


async def handle_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
  global table_counter
  if (
      not update.message
      or update.effective_chat.type == "private"
      or not update.message.text
  ):
    return
  save_user(update.effective_user)

  lines = [
      l.strip() for l in update.message.text.strip().splitlines() if l.strip()
  ]
  if len(lines) < 3:
    return

  num_match = re.match(r"^(\d+)", lines[-1])
  if not num_match:
    return
  amount = int(num_match.group(1))
  if amount <= 0:
    return

  # यूज़र का टेबल लगाने वाला मैसेज डिलीट करें
  asyncio.create_task(auto_del(update.message, 2))

  players = []
  for ent in update.message.entities or []:
    if ent.type == "text_mention" and ent.user and not ent.user.is_bot:
      if await is_admin(update, context, ent.user.id):
        m = await update.message.reply_text(
            "❌ एडमिन के बीच या एडमिन के साथ मैच नहीं लग सकता!"
        )
        asyncio.create_task(auto_del(m, 4))
        return
      save_user(ent.user)
      disp = (
          f"@{ent.user.username}" if ent.user.username else ent.user.first_name
      )
      if not any(p == str(ent.user.id) for p in players):
        players.append((str(ent.user.id), disp))

  for line in lines[:-1]:
    if len(players) >= 2:
      break
    for w in line.split():
      if w.startswith("@"):
        tid, tdisp, _ = get_or_create_by_username(w)
        if await is_admin(update, context, tid):
          m = await update.message.reply_text(
              "❌ एडमिन के बीच या एडमिन के साथ मैच नहीं लग सकता!"
          )
          asyncio.create_task(auto_del(m, 4))
