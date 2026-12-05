from datetime import datetime
import sqlite3
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

# अपना Bot Token और Admin की Telegram User ID यहाँ डालें
TOKEN = "YOUR_BOT_TOKEN_HERE"
ADMIN_IDS = [8792444260]  # यहाँ अपनी और बाकी एडमिन्स की User ID डालें

# डेटाबेस कनेक्शन
conn = sqlite3.connect("sk_club_full.db", check_same_thread=False)
cursor = conn.cursor()

# यूज़र्स टेबल (Balance, Stats, PIN)
cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        balance INTEGER DEFAULT 0,
        matches INTEGER DEFAULT 0,
        wins INTEGER DEFAULT 0,
        losses INTEGER DEFAULT 0,
        pin TEXT DEFAULT 'Not Set'
    )
""")

# एक्टिव और पुराने टेबल्स का डेटा
cursor.execute("""
    CREATE TABLE IF NOT EXISTS tables (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        table_no INTEGER,
        date_str TEXT,
        p1_id INTEGER,
        p1_name TEXT,
        p2_id INTEGER,
        p2_name TEXT,
        amount INTEGER,
        note TEXT,
        status TEXT DEFAULT 'ACTIVE',
        chat_id INTEGER,
        message_id INTEGER
    )
""")
conn.commit()


# यूज़र डेटा प्राप्त करना या नया बनाना
def get_user_by_id(user_id):
  cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
  return cursor.fetchone()


def get_user_by_username(username):
  clean_user = username.replace("@", "").lower()
  cursor.execute(
      "SELECT * FROM users WHERE LOWER(username) = ?", (clean_user,)
  )
  return cursor.fetchone()


def register_user(user):
  data = get_user_by_id(user.id)
  uname = user.username if user.username else f"user_{user.id}"
  if not data:
    cursor.execute(
        "INSERT INTO users (user_id, username, first_name) VALUES (?, ?, ?)",
        (user.id, uname, user.first_name),
    )
    conn.commit()
  else:
    cursor.execute(
        "UPDATE users SET username = ?, first_name = ? WHERE user_id = ?",
        (uname, user.first_name, user.id),
    )
    conn.commit()
  return get_user_by_id(user.id)


# आज का अगला टेबल नंबर निकालना (हर 24 घंटे / नई तारीख पर 1 से शुरू होगा)
def get_next_table_no():
  today = datetime.now().strftime("%Y-%m-%d")
  cursor.execute("SELECT MAX(table_no) FROM tables WHERE date_str = ?", (today,))
  res = cursor.fetchone()[0]
  return 1 if res is None else res + 1


# 1. /start कमांड (पर्सनल चैट में INFO और अपडेट)
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
  user = update.effective_user
  data = register_user(user)
  if update.effective_chat.type != "private":
    await update.message.reply_text(
        "✅ आपका अकाउंट रजिस्टर हो गया है। बैलेंस देखने के लिए बॉट को पर्सनल में"
        " /start करें।"
    )
    return

  _, username, first_name, balance, matches, wins, losses, pin = data
  text = (
      f"🧾 **{first_name}'s INFO**\n\n"
      f"💠 Balance: ₹{balance}\n"
      f"📊 Stats: {matches} matches | 🏆 {wins} wins | ❌ {losses} losses\n"
      f"👤 Username: @{username}\n"
      f"🆔 User ID: `{user.id}`\n"
      f"🔐 Security PIN: `{pin}`\n"
      f"🔔 Notifications: Active"
  )
  kb = [
      [InlineKeyboardButton("💰 BALANCE", callback_data="refresh_info")],
      [
          InlineKeyboardButton("📞 SUPPORT", url="https://t.me"),
          InlineKeyboardButton("🔄", callback_data="refresh_info"),
      ],
  ]
  await update.message.reply_text(
      text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown"
  )


# 2. /pin कमांड (यूज़र अपना पिन सेट करेगा)
async def set_pin(update: Update, context: ContextTypes.DEFAULT_TYPE):
  if update.effective_chat.type != "private":
    await update.message.reply_text(
        "⚠️ सुरक्षा के लिए पिन सिर्फ बॉट की पर्सनल चैट में सेट करें!"
    )
    return
  register_user(update.effective_user)
  if not context.args or len(context.args[0]) != 4 or not context.args[0].isdigit():
    await update.message.reply_text("सही फॉर्मेट: `/pin 1234` (4 अंकों का नंबर)", parse_mode="Markdown")
    return

  new_pin = context.args[0]
  cursor.execute(
      "UPDATE users SET pin = ? WHERE user_id = ?",
      (new_pin, update.effective_user.id),
  )
  conn.commit()
  await update.message.reply_text(
      f"🔐 आपका नया PIN `{new_pin}` सफलतापूर्वक सेट हो गया है।",
      parse_mode="Markdown",
  )


# 3. एडमिन बैलेंस जोड़ना (/addbal UserID Amount)
async def add_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
  if update.effective_user.id not in ADMIN_IDS:
    return
  try:
    uid = int(context.args[0])
    amt = int(context.args[1])
    cursor.execute(
        "UPDATE users SET balance = balance + ? WHERE user_id = ?", (amt, uid)
    )
    conn.commit()
    await update.message.reply_text(f"✅ ID `{uid}` में ₹{amt} जोड़ दिए गए।", parse_mode="Markdown")
    try:
      await context.bot.send_message(
          uid,
          f"🔔 **Balance Added!**\nआपके वॉलेट में **₹{amt}** जोड़ दिए गए हैं।",
          parse_mode="Markdown",
      )
    except:
      pass
  except:
    await update.message.reply_text("फॉर्मेट: `/addbal 8792444260 500`", parse_mode="Markdown")


# 4. एडमिन बैलेंस घटाना (/minusbal UserID Amount)
async def minus_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
  if update.effective_user.id not in ADMIN_IDS:
    return
  try:
    uid = int(context.args[0])
    amt = int(context.args[1])
    cursor.execute(
        "UPDATE users SET balance = balance - ? WHERE user_id = ?", (amt, uid)
    )
    conn.commit()
    await update.message.reply_text(f"✅ ID `{uid}` से ₹{amt} काट लिए गए।", parse_mode="Markdown")
    try:
      await context.bot.send_message(
          uid,
          f"🔔 **Balance Deducted!**\nआपके वॉलेट से **₹{amt}** काट लिए गए हैं।",
          parse_mode="Markdown",
      )
    except:
      pass
  except:
    await update.message.reply_text("फॉर्मेट: `/minusbal 8792444260 200`", parse_mode="Markdown")


# 5. नई टेबल लगाना (/table @user1 @user2 100 full)
async def create_table(update: Update, context: ContextTypes.DEFAULT_TYPE):
  if update.effective_user.id not in ADMIN_IDS:
    return
  try:
    u1_str = context.args[0]
    u2_str = context.args[1]
    amt = int(context.args[2])
    note = " ".join(context.args[3:]) if len(context.args) > 3 else ""

    u1 = get_user_by_username(u1_str)
    u2 = get_user_by_username(u2_str)

    if not u1 or not u2:
      await update.message.reply_text(
          "❌ दोनों खिलाड़ियों का बॉट में रजिस्टर (/start) होना ज़रूरी है!"
      )
      return

    if u1[3] < amt or u2[3] < amt:
      await update.message.reply_text(
          f"❌ कम बैलेंस! {u1[1]} (₹{u1[3]}) या {u2[1]} (₹{u2[3]}) के पास ₹{amt} नहीं हैं।"
      )
      return

    # दोनों के खाते से पैसे काटना
    cursor.execute(
        "UPDATE users SET balance = balance - ? WHERE user_id = ?", (amt, u1[0])
    )
    cursor.execute(
        "UPDATE users SET balance = balance - ? WHERE user_id = ?", (amt, u2[0])
    )

    t_no = get_next_table_no()
    today = datetime.now().strftime("%Y-%m-%d")

    cursor.execute(
        """
            INSERT INTO tables (table_no, date_str, p1_id, p1_name, p2_id, p2_name, amount, note, chat_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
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

    msg_text = (
        f"👑 **SK NIGHT CLUB** 👑\n"
        f"**TABLE NO {t_no}**\n\n"
        f"(1). {u1[1].upper()}\n\n"
        f"(2). {u2[1].upper()}\n\n"
        f"₹{amt} 🎲 {note}"
    )

    kb = [
        [
            InlineKeyboardButton("🏆 P1 W", callback_data=f"win_{db_id}_1"),
            InlineKeyboardButton("🏆 P2 W", callback_data=f"win_{db_id}_2"),
        ],
        [InlineKeyboardButton("CANCEL", callback_data=f"cancel_{db_id}")],
    ]
    sent_msg = await update.message.reply_text(
        msg_text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown"
    )

    cursor.execute(
        "UPDATE tables SET message_id = ? WHERE id = ?",
        (sent_msg.message_id, db_id),
    )
    conn.commit()
  except Exception as e:
    await update.message.reply_text(
        "सही फॉर्मेट: `/table @player1 @player2 100 full no iphone`",
        parse_mode="Markdown",
    )


# रिज़ल्ट अपडेट करने का मुख्य फंक्शन
async def process_result(context, db_id, action, chat_id=None, message_id=None):
  cursor.execute("SELECT * FROM tables WHERE id = ?", (db_id,))
  t = cursor.fetchone()
  if not t or t[9] != "ACTIVE":
    return False

  _, t_no, _, p1_id, p1_name, p2_id, p2_name, amt, note, _, c_id, m_id = t
  total_win = amt * 2  # अगर कमीशन काटना हो तो यहाँ बदलाव करें (जैसे int(amt * 1.9))

  if action == "1":
    # P1 जीता (नाम के आगे ✅)
    cursor.execute(
        "UPDATE users SET balance = balance + ?, matches = matches + 1, wins ="
        " wins + 1 WHERE user_id = ?",
        (total_win, p1_id),
    )
    cursor.execute(
        "UPDATE users SET matches = matches + 1, losses = losses + 1 WHERE"
        " user_id = ?",
        (p2_id,),
    )
    cursor.execute("UPDATE tables SET status = 'COMPLETED' WHERE id = ?", (db_id,))
    new_text = (
        f"👑 **SK NIGHT CLUB** 👑\n"
        f"**TABLE NO {t_no}**\n\n"
        f"(1). {p1_name} ✅\n\n"
        f"(2). {p2_name}\n\n"
        f"₹{amt} 🎲 {note}"
    )
    try:
      await context.bot.send_message(
          p1_id,
          f"🏆 बधाई हो! आप Table No {t_no} जीत गए। आपके खाते में ₹{total_win} जुड़ गए हैं।",
      )
      await context.bot.send_message(
          p2_id, f"❌ आप Table No {t_no} (₹{amt}) हार गए हैं।"
      )
    except:
      pass

  elif action == "2":
    # P2 जीता (नाम के आगे ✅)
    cursor.execute(
