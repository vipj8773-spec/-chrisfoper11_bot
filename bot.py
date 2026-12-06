from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
import sqlite3
import threading
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

# अपना बॉट टोकन यहाँ डालें
TOKEN = "YOUR_BOT_TOKEN_HERE"
ADMIN_IDS = [8783427296]

# --- Render Web Service को चालू रखने के लिए छोटा सर्वर ---
class KeepAliveHandler(BaseHTTPRequestHandler):

  def do_GET(self):
    self.send_response(200)
    self.end_headers()
    self.wfile.write(b"Bot is running!")


def run_web_server():
  port = int(os.environ.get("PORT", 8080))
  server = HTTPServer(("0.0.0.0", port), KeepAliveHandler)
  server.serve_forever()


# --- Database Setup ---
conn = sqlite3.connect("sk_club.db", check_same_thread=False)
cursor = conn.cursor()

cursor.execute(
    "CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, username"
    " TEXT, first_name TEXT, balance INTEGER DEFAULT 0, matches INTEGER DEFAULT"
    " 0, wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, pin TEXT DEFAULT 'Not"
    " Set')"
)
cursor.execute(
    "CREATE TABLE IF NOT EXISTS tables (id INTEGER PRIMARY KEY AUTOINCREMENT,"
    " table_no INTEGER, date_str TEXT, p1_id INTEGER, p1_name TEXT, p2_id"
    " INTEGER, p2_name TEXT, amount INTEGER, note TEXT, status TEXT DEFAULT"
    " 'ACTIVE', chat_id INTEGER, message_id INTEGER)"
)
conn.commit()


def get_user(uid):
  cursor.execute("SELECT * FROM users WHERE user_id = ?", (uid,))
  return cursor.fetchone()


def get_by_uname(uname):
  cursor.execute(
      "SELECT * FROM users WHERE LOWER(username) = ?",
      (uname.replace("@", "").lower(),),
  )
  return cursor.fetchone()


def reg_user(user):
  uname = user.username if user.username else f"user_{user.id}"
  if not get_user(user.id):
    cursor.execute(
        "INSERT INTO users (user_id, username, first_name) VALUES (?, ?, ?)",
        (user.id, uname, user.first_name),
    )
  else:
    cursor.execute(
        "UPDATE users SET username = ?, first_name = ? WHERE user_id = ?",
        (uname, user.first_name, user.id),
    )
  conn.commit()
  return get_user(user.id)


def next_t_no():
  today = datetime.now().strftime("%Y-%m-%d")
  cursor.execute("SELECT MAX(table_no) FROM tables WHERE date_str = ?", (today,))
  res = cursor.fetchone()[0]
  return 1 if res is None else res + 1


# --- Bot Commands ---
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
  data = reg_user(update.effective_user)
  if update.effective_chat.type != "private":
    await update.message.reply_text("✅ रजिस्टर हो गया! बैलेंस के लिए बॉट को DM में /start करें।")
    return
  _, uname, fname, bal, m, w, l, pin = data
  txt = f"🧾 **{fname}'s INFO**\n\n💠 Balance: ₹{bal}\n📊 Stats: {m} matches | 🏆 {w} wins | ❌ {l} losses\n👤 Username: @{uname}\n🆔 User ID: `{update.effective_user.id}`\n🔐 PIN: `{pin}`"
  kb = [[InlineKeyboardButton("🔄 REFRESH", callback_data="ref")]]
  await update.message.reply_text(
      txt, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown"
  )


async def set_pin(update: Update, context: ContextTypes.DEFAULT_TYPE):
  if (
      update.effective_chat.type != "private"
      or not context.args
      or len(context.args[0]) != 4
  ):
    await update.message.reply_text("पर्सनल चैट में लिखें: `/pin 1234`", parse_mode="Markdown")
    return
  reg_user(update.effective_user)
  cursor.execute(
      "UPDATE users SET pin = ? WHERE user_id = ?",
      (context.args[0], update.effective_user.id),
  )
  conn.commit()
  await update.message.reply_text(f"🔐 PIN `{context.args[0]}` सेट हो गया!", parse_mode="Markdown")


async def add_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
  if update.effective_user.id not in ADMIN_IDS:
    return
  try:
    uid, amt = int(context.args[0]), int(context.args[1])
    cursor.execute(
        "UPDATE users SET balance = balance + ? WHERE user_id = ?", (amt, uid)
    )
    conn.commit()
    await update.message.reply_text(f"✅ ID `{uid}` में ₹{amt} जुड़ गए।", parse_mode="Markdown")
    await context.bot.send_message(uid, f"🔔 आपके वॉलेट में ₹{amt} जोड़ दिए गए हैं।")
  except:
    await update.message.reply_text("फॉर्मेट: `/addbal UserID Amount`", parse_mode="Markdown")


async def minus_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
  if update.effective_user.id not in ADMIN_IDS:
    return
  try:
    uid, amt = int(context.args[0]), int(context.args[1])
    cursor.execute(
        "UPDATE users SET balance = balance - ? WHERE user_id = ?", (amt, uid)
    )
    conn.commit()
    await update.message.reply_text(f"✅ ID `{uid}` से ₹{amt} कट गए।", parse_mode="Markdown")
    await context.bot.send_message(uid, f"🔔 आपके वॉलेट से ₹{amt} काट लिए गए हैं।")
  except:
    await update.message.reply_text("फॉर्मेट: `/minusbal UserID Amount`", parse_mode="Markdown")


async def create_table(update: Update, context: ContextTypes.DEFAULT_TYPE):
  if update.effective_user.id not in ADMIN_IDS:
    return
  try:
    u1, u2 = get_by_uname(context.args[0]), get_by_uname(context.args[1])
    amt = int(context.args[2])
    note = " ".join(context.args[3:]) if len(context.args) > 3 else ""
    if not u1 or not u2 or u1[3] < amt or u2[3] < amt:
      await update.message.reply_text(
          "❌ खिलाड़ी रजिस्टर नहीं हैं या बैलेंस कम है!"
      )
      return
    cursor.execute(
        "UPDATE users SET balance = balance - ? WHERE user_id IN (?, ?)",
        (amt, u1[0], u2[0]),
    )
    t_no, today = next_t_no(), datetime.now().strftime("%Y-%m-%d")
    cursor.execute(
        "INSERT INTO tables (table_no, date_str, p1_id, p1_name, p2_id,"
        " p2_name, amount, note, chat_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            t_no,
            today,
            u1[0],
            u1[1].upper(),
            u2[0],
            u2[1].upper(),
            amt,
            note,
            update.effective_chat.id,
        ),
    )
    db_id = cursor.lastrowid
    conn.commit()
    msg = f"👑 **SK NIGHT CLUB** 👑\n**TABLE NO {t_no}**\n\n(1). {u1[1].upper()}\n\n(2). {u2[1].upper()}\n\n₹{amt} 🎲 {note}"
    kb = [
        [
            InlineKeyboardButton("🏆 P1 W", callback_data=f"w_{db_id}_1"),
            InlineKeyboardButton("🏆 P2 W", callback_data=f"w_{db_id}_2"),
        ],
        [InlineKeyboardButton("CANCEL", callback_data=f"c_{db_id}")],
    ]
    sent = await update.message.reply_text(
        msg, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown"
    )
    cursor.execute(
        "UPDATE tables SET message_id = ? WHERE id = ?", (sent.message_id, db_id)
    )
    conn.commit()
  except:
    await update.message.reply_text("फॉर्मेट: `/table @p1 @p2 100 full`", parse_mode="Markdown")


async def res_process(context, db_id, act):
  cursor.execute("SELECT * FROM tables WHERE id = ?", (db_id,))
  t = cursor.fetchone()
  if not t or t[9] != "ACTIVE":
    return
  _, t_no, _, p1_id, p1_n, p2_id, p2_n, amt, note, _, c_id, m_id = t
  win_amt = amt * 2
  if act == "1":
    cursor.execute(
        "UPDATE users SET balance = balance + ?, matches = matches + 1, wins ="
        " wins + 1 WHERE user_id = ?",
        (win_amt, p1_id),
    )
    cursor.execute(
        "UPDATE users SET matches = matches + 1, losses = losses + 1 WHERE"
        " user_id = ?",
        (p2_id,),
    )
    cursor.execute("UPDATE tables SET status = 'DONE' WHERE id = ?", (db_id,))
    txt = f"👑 **SK NIGHT CLUB** 👑\n**TABLE NO {t_no}**\n\n(1). {p1_n} ✅\n\n(2). {p2_n}\n\n₹{amt} 🎲 {note}"
  elif act == "2":
    cursor.execute(
        "UPDATE users SET balance = balance + ?, matches = matches + 1, wins ="
        " wins + 1 WHERE user_id = ?",
        (win_amt, p2_id),
    )
    cursor.execute(
        "UPDATE users SET matches = matches + 1, losses = losses + 1 WHERE"
        " user_id = ?",
        (p1_id,),
    )
    cursor.execute("UPDATE tables SET status = 'DONE' WHERE id = ?", (db_id,))
    txt = f"👑 **SK NIGHT CLUB** 👑\n**TABLE NO {t_no}**\n\n(1). {p1_n}\n\n(2). {p2_n} ✅\n\n₹{amt} 🎲 {note}"
  else:
    cursor.execute(
        "UPDATE users SET balance = balance + ? WHERE user_id IN (?, ?)",
        (amt, p1_id, p2_id),
    )
    cursor.execute("UPDATE tables SET status = 'CANCEL' WHERE id = ?", (db_id,))
    txt = f"👑 **SK NIGHT CLUB** 👑\n**TABLE NO {t_no}**\n\n(1). {p1_n}\n\n(2). {p2_n}\n\n₹{amt} 🎲 {note}\n\n❌ **CANCELLED**"
  conn.commit()
  try:
    await context.bot.edit_message_text(
        chat_id=c_id, message_id=m_id, text=txt, parse_mode="Markdown"
    )
  except:
    pass


async def active_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
  today = datetime.now().strftime("%Y-%m-%d")
  cursor.execute(
      "SELECT table_no, p1_name, p2_name, amount FROM tables WHERE date_str ="
      " ? AND status = 'ACTIVE'",
      (today,),
  )
  rows = cursor.fetchall()
  if not rows:
    await update.message.reply_text("✅ कोई Active टेबल नहीं है।")
    return
  msg = "📋 **ACTIVE TABLES:**\n" + "\n".join(
      [f"🔹 Table {r[0]}: {r[1]} vs {r[2]} (₹{r[3]})" for r in rows]
  )
  await update.message.reply_text(msg, parse_mode="Markdown")


async def win_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
  if update.effective_user.id not in ADMIN_IDS:
    return
  try:
    t_no = int(context.args[0])
    w_name = context.args[1].replace("@", "").upper()
    today = datetime.now().strftime("%Y-%m-%d")
    cursor.execute(
        "SELECT id, p1_name, p2_name FROM tables WHERE table_no = ? AND"
        " date_str = ? AND status = 'ACTIVE'",
        (t_no, today),
    )
    t = cursor.fetchone()
    if t and w_name == t[1]:
      await res_process(context, t[0], "1")
    elif t and w_name == t[2]:
      await res_process(context, t[0], "2")
    else:
      await update.message.reply_text("❌ टेबल या खिलाड़ी नहीं मिला।")
  except:
    await update.message.reply_text("फॉर्मेट: `/win 1 @MOHD`", parse_mode="Markdown")
import time
import traceback


def main():
  threading.Thread(target=run_web_server, daemon=True).start()
  while True:
    try:
      print("=== BOT STARTING NOW ===", flush=True)
      app = Application.builder().token(TOKEN).build()
      app.add_handler(CommandHandler("start", start_cmd))
      app.add_handler(CommandHandler("pin", set_pin))
      app.add_handler(CommandHandler("addbal", add_bal))
      app.add_handler(CommandHandler("minusbal", minus_bal))
      app.add_handler(CommandHandler("table", create_table))
      app.add_handler(CommandHandler("active", active_cmd))
      app.add_handler(CommandHandler("win", win_cmd))
      app.add_handler(CallbackQueryHandler(btn_click))
      app.run_polling()
    except Exception as e:
      print("!!! ASLI ERROR YE HAI !!!", flush=True)
      traceback.print_exc()
      time.sleep(15)


if __name__ == "__main__":
  main()
