import sqlite3
from datetime import datetime, timezone, timedelta
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = "YOUR_BOT_TOKEN"
SUPPORT_USERNAME = "outlawabod"
IST = timezone(timedelta(hours=5, minutes=30))

bot = telebot.TeleBot(BOT_TOKEN)

def init_db():
    conn = sqlite3.connect("club_bot.db")
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            name TEXT,
            username TEXT,
            balance INTEGER DEFAULT 0,
            matches INTEGER DEFAULT 0,
            wins INTEGER DEFAULT 0,
            losses INTEGER DEFAULT 0,
            group_id TEXT DEFAULT 'Not registered'
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS tables (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            table_date TEXT,
            table_no INTEGER,
            message_id INTEGER,
            chat_id INTEGER,
            p1_id INTEGER,
            p1_name TEXT,
            p2_id INTEGER,
            p2_name TEXT,
            amount INTEGER,
            mode TEXT,
            notes TEXT DEFAULT '',
            status TEXT DEFAULT 'OPEN'
        )
    """)
    conn.commit()
    conn.close()

init_db()

def get_today_str():
    return datetime.now(IST).strftime("%Y-%m-%d")

def get_next_table_no(chat_id):
    today = get_today_str()
    conn = sqlite3.connect("club_bot.db")
    c = conn.cursor()
    c.execute("SELECT MAX(table_no) FROM tables WHERE chat_id = ? AND table_date = ?", (chat_id, today))
    max_no = c.fetchone()[0]
    conn.close()
    return (max_no + 1) if max_no else 1

def is_admin(chat_id, user_id):
    try:
        member = bot.get_chat_member(chat_id, user_id)
        return member.status in ['administrator', 'creator']
    except Exception:
        return False

def get_or_create_user(user, group_id=None):
    conn = sqlite3.connect("club_bot.db")
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE user_id = ?", (user.id,))
    row = c.fetchone()
    uname = f"@{user.username}" if user.username else "None"
    if not row:
        gid = str(group_id) if group_id else "Not registered"
        c.execute(
            "INSERT INTO users (user_id, name, username, group_id) VALUES (?, ?, ?, ?)",
            (user.id, user.first_name, uname, gid)
        )
        conn.commit()
        c.execute("SELECT * FROM users WHERE user_id = ?", (user.id,))
        row = c.fetchone()
    else:
        if group_id and row[7] == "Not registered":
            c.execute("UPDATE users SET group_id = ?, name = ?, username = ? WHERE user_id = ?",
                      (str(group_id), user.first_name, uname, user.id))
            conn.commit()
            c.execute("SELECT * FROM users WHERE user_id = ?", (user.id,))
            row = c.fetchone()
    conn.close()
    return row

def build_table_text(table_no, p1_name, p2_name, amount, mode, notes="", winner=None):
    p1_display = f"{p1_name} ✅" if winner == "P1" else p1_name
    p2_display = f"{p2_name} ✅" if winner == "P2" else p2_name

    text = (
        f"👑<b>SK NIGHT CLUB</b>👑\n"
        f"<b>TABLE NO {table_no}</b>\n\n"
        f"(1). {p1_display}\n\n"
        f"(2). {p2_display}\n\n"
        f"₹{amount} 🎲 {mode}"
    )
    if notes.strip():
        text += f"\n\n📝 <b>Notes:</b>\n{notes.strip()}"
    if winner == "CANCEL":
        text += "\n\n❌ <b>TABLE CANCELLED</b>"
    return text

def get_table_buttons():
    markup = InlineKeyboardMarkup()
    markup.row(
        InlineKeyboardButton("🏆 P1 W", callback_data="p1_win"),
        InlineKeyboardButton("🏆 P2 W", callback_data="p2_win")
    )
    markup.row(InlineKeyboardButton("CANCEL", callback_data="cancel"))
    return markup

@bot.message_handler(commands=['start'], chat_types=['private'])
def private_start(message):
    row = get_or_create_user(message.from_user)
    user_id, name, username, balance, matches, wins, losses, group_id = row
    info = (
        f"🪪 <b>{name}'s INFO</b>\n\n"
        f"💰 Balance: ₹{balance}\n"
        f"📊 Stats: {matches} matches | 🏆 {wins} wins | ❌ {losses} losses\n"
        f"👤 Username: {username}\n"
        f"🆔 User ID: <code>{user_id}</code>\n"
        f"👥 Group ID: {group_id}\n"
        f"🔔 Notifications: Active\n"
        f"🛡️ Identity tracking: Active"
    )
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("💰 BALANCE", callback_data="check_balance"))
    markup.row(
        InlineKeyboardButton("SUPPORT ↗", url=f"https://t.me{SUPPORT_USERNAME}"),
        InlineKeyboardButton("🔄", callback_data="refresh_info")
    )
    bot.send_message(message.chat.id, info, parse_mode="HTML", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data in ["check_balance", "refresh_info"])
def private_callbacks(call):
    row = get_or_create_user(call.from_user)
    if call.data == "check_balance":
        bot.answer_callback_query(call.id, f"💰 Current Balance: ₹{row[3]}", show_alert=True)
    elif call.data == "refresh_info":
        user_id, name, username, balance, matches, wins, losses, group_id = row
        info = (
            f"🪪 <b>{name}'s INFO</b>\n\n"
            f"💰 Balance: ₹{balance}\n"
            f"📊 Stats: {matches} matches | 🏆 {wins} wins | ❌ {losses} losses\n"
            f"👤 Username: {username}\n"
            f"🆔 User ID: <code>{user_id}</code>\n"
            f"👥 Group ID: {group_id}\n"
            f"🔔 Notifications: Active\n"
            f"🛡️ Identity tracking: Active"
        )
        try:
            bot.edit_message_text(info, call.message.chat.id, call.message.message_id, parse_mode="HTML", reply_markup=call.message.reply_markup)
        except Exception:
            pass
        bot.answer_callback_query(call.id, "अपडेट हो गया!")

@bot.message_handler(commands=['addbal'])
def admin_add_balance(message):
    if message.chat.type != 'private' and not is_admin(message.chat.id, message.from_user.id):
        return
    parts = message.text.split()
    if len(parts) != 3:
        bot.reply_to(message, "सही तरीका: <code>/addbal USER_ID AMOUNT</code>", parse_mode="HTML")
        return
    try:
        target_id = int(parts[1])
        amount = int(parts[2])
        conn = sqlite3.connect("club_bot.db")
        c = conn.cursor()
        c.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, target_id))
        conn.commit()
        c.execute("SELECT balance FROM users WHERE user_id = ?", (target_id,))
        res = c.fetchone()
        conn.close()
        if res:
            bot.reply_to(message, f"✅ <code>{target_id}</code> का नया बैलेंस: ₹{res[0]}", parse_mode="HTML")
            bot.send_message(target_id, f"💰 <b>बैलेंस अपडेट:</b> ₹{amount}\nनया बैलेंस: ₹{res[0]}", parse_mode="HTML")
    except Exception as e:
        bot.reply_to(message, f"Error: {e}")

@bot.message_handler(commands=['table'], chat_types=['group', 'supergroup'])
def create_group_table(message):
    if not is_admin(message.chat.id, message.from_user.id):
        return

    if not message.reply_to_message:
        bot.reply_to(message, "Player 1 के मैसेज पर रिप्लाई करके लिखें:\n<code>/table PLAYER2_ID AMOUNT MODE</code>", parse_mode="HTML")
        return

    parts = message.text.split(maxsplit=3)
    if len(parts) < 3:
        return

    p1_user = message.reply_to_message.from_user
    get_or_create_user(p1_user, message.chat.id)
    p1_id = p1_user.id
    p1_name = p1_user.first_name.upper()

    try:
        p2_id = int(parts[1])
        amount = int(parts[2])
    except ValueError:
        return

    mode = parts[3] if len(parts) > 3 else "full"
    today = get_today_str()
    table_no = get_next_table_no(message.chat.id)

    conn = sqlite3.connect("club_bot.db")
    c = conn.cursor()
    c.execute("SELECT name FROM users WHERE user_id = ?", (p2_id,))
    p2_row = c.fetchone()
    p2_name = p2_row[0].upper() if p2_row else f"USER_{p2_id}"

    table_text = build_table_text(table_no, p1_name, p2_name, amount, mode)
    sent = bot.send_message(message.chat.id, table_text, parse_mode="HTML", reply_markup=get_table_buttons())

    c.execute(
        """INSERT INTO tables (table_date, table_no, message_id, chat_id, p1_id, p1_name, p2_id, p2_name, amount, mode)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (today, table_no, sent.message_id, message.chat.id, p1_id, p1_name, p2_id, p2_name, amount, mode)
    )
    conn.commit()
    conn.close()

    try:
        bot.delete_message(message.chat.id, message.message_id)
    except Exception:
        pass

def finalize_table_result(table_row, winner_side):
    db_id, t_date, table_no, msg_id, chat_id, p1_id, p1_name, p2_id, p2_name, amount, mode, notes, status = table_row
    conn = sqlite3.connect("club_bot.db")
    c = conn.cursor()

    if winner_side == "CANCEL":
        c.execute("UPDATE tables SET status = 'CANCELLED' WHERE id = ?", (db_id,))
        conn.commit()
        conn.close()
        new_text = build_table_text(table_no, p1_name, p2_name, amount, mode, notes, winner="CANCEL")
        try:
            bot.edit_message_text(new_text, chat_id, msg_id, parse_mode="HTML")
        except Exception:
            bot.send_message(chat_id, new_text, parse_mode="HTML")
        return

    winner_id, winner_name, loser_id, loser_name = (p1_id, p1_name, p2_id, p2_name) if winner_side == "P1" else (p2_id, p2_name, p1_id, p1_name)

    c.execute("UPDATE users SET balance = balance + ?, matches = matches + 1, wins = wins + 1 WHERE user_id = ?", (amount, winner_id))
    c.execute("UPDATE users SET balance = balance - ?, matches = matches + 1, losses = losses + 1 WHERE user_id = ?", (amount, loser_id))
    c.execute("UPDATE tables SET status = 'COMPLETED' WHERE id = ?", (db_id,))
    conn.commit()
    conn.close()

    new_text = build_table_text(table_no, p1_name, p2_name, amount, mode, notes, winner=winner_side)
    try:
