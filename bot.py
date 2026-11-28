import logging
import re
import sqlite3
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)

# लॉगिंग सेटअप
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)

# डेटाबेस सेटअप (ताकि बैलेंस हमेशा सेव रहे)
conn = sqlite3.connect("ludo_bot.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_key TEXT PRIMARY KEY,
        user_id INTEGER,
        display_name TEXT,
        username TEXT,
        balance REAL DEFAULT 0
    )
""")
cursor.execute("""
    CREATE TABLE IF NOT EXISTS settings (
        chat_id INTEGER PRIMARY KEY,
        pin_msg_id INTEGER,
        table_counter INTEGER DEFAULT 1
    )
""")
conn.commit()

tables = {}

# नंबर को साफ फॉर्मेट में दिखाने के लिए (जैसे 100.0 को 100 और 747.5 को 747.5)
def fmt_num(val):
    return int(val) if val == int(val) else round(val, 2)

# एडमिन चेक
async def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    member = await context.bot.get_chat_member(chat_id, user_id)
    return member.status in ["administrator", "creator"]

# यूजर डेटा सेव/अपडेट करना
def upsert_user(key: str, display_name: str, user_id: int = None, username: str = None):
    key = key.lower().strip()
    cursor.execute("SELECT user_id, display_name, username FROM users WHERE user_key = ?", (key,))
    row = cursor.fetchone()
    if not row:
        cursor.execute(
            "INSERT INTO users (user_key, user_id, display_name, username, balance) VALUES (?, ?, ?, ?, 0)",
            (key, user_id, display_name, username),
        )
    else:
        new_uid = user_id if user_id else row
        new_disp = display_name if display_name else row
        new_uname = username if username else row
        cursor.execute(
            "UPDATE users SET user_id = ?, display_name = ?, username = ? WHERE user_key = ?",
            (new_uid, new_disp, new_uname, key),
        )
    conn.commit()

# हर मैसेज से यूजर की जानकारी ट्रैक करना
async def track_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or user.is_bot:
        return
    key = user.username.lower() if user.username else str(user.id)
    upsert_user(key, user.first_name, user.id, user.username)

# पिन की गई मास्टर बैलेंस लिस्ट को अपडेट करना (फोटो के जैसा डिज़ाइन)
async def update_pinned_list(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    cursor.execute("SELECT user_key, user_id, display_name, username, balance FROM users WHERE balance != 0")
    rows = cursor.fetchall()

    # नाम के अनुसार A-Z सॉर्ट करें
    rows.sort(key=lambda x: x.lower())

    sep = "=::=::=::=::=::=::=::=::=::=::="
    lines = ["💖 Thanks everyone for playing with us! 💰\n", sep]

    for idx, (ukey, uid, disp, uname, bal) in enumerate(rows, start=1):
        safe_name = disp.replace("<", "").replace(">", "")
        if uid:
            name_link = f'<a href="tg://user?id={uid}">{safe_name}</a>'
        elif uname:
            name_link = f'<a href="https://t.me{uname}">{safe_name}</a>'
        else:
            name_link = safe_name

        lines.append(f"{idx}. {name_link} = {fmt_num(bal)}")

        # हर 10 नाम के बाद सेपरेटर लाइन जोड़ें
        if idx % 10 == 0 and idx != len(rows):
            lines.append(sep)

    lines.append(sep)
    full_text = "\n".join(lines)

    cursor.execute("SELECT pin_msg_id FROM settings WHERE chat_id = ?", (chat_id,))
    setting = cursor.fetchone()
    pin_msg_id = setting if setting else None

    try:
        if pin_msg_id:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=pin_msg_id,
                text=full_text,
                parse_mode="HTML",
                disable_web_page_preview=True,
            )
            return
    except Exception:
        pass

    msg = await context.bot.send_message(
        chat_id=chat_id,
        text=full_text,
        parse_mode="HTML",
        disable_web_page_preview=True,
    )
    await context.bot.pin_chat_message(chat_id=chat_id, message_id=msg.message_id)
    cursor.execute(
        "INSERT OR REPLACE INTO settings (chat_id, pin_msg_id, table_counter) VALUES (?, ?, COALESCE((SELECT table_counter FROM settings WHERE chat_id = ?), 1))",
        (chat_id, msg.message_id, chat_id),
    )
    conn.commit()

# यूजर को ढूंढने का हेल्पर (Reply या @username से)
def resolve_target(update: Update, args: list):
    if update.message.reply_to_message:
        u = update.message.reply_to_message.from_user
        key = u.username.lower() if u.username else str(u.id)
        upsert_user(key, u.first_name, u.id, u.username)
        return key, float(args)
    elif len(args) >= 2:
        raw = args.replace("@", "").strip()
        key = raw.lower()
        upsert_user(key, raw, None, raw)
        return key, float(args)
    return None, 0

# /add कमांड
async def add_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    try:
        key, amount = resolve_target(update, context.args)
        if not key:
            return
        cursor.execute("UPDATE users SET balance = balance + ? WHERE user_key = ?", (amount, key))
        conn.commit()
        await update.message.delete()
        await update_pinned_list(update.effective_chat.id, context)
    except Exception as e:
        logging.error(f"Add error: {e}")

# /minus कमांड
async def minus_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    try:
        key, amount = resolve_target(update, context.args)
        if not key:
            return
        cursor.execute("UPDATE users SET balance = balance - ? WHERE user_key = ?", (amount, key))
        conn.commit()
        await update.message.delete()
        await update_pinned_list(update.effective_chat.id, context)
    except Exception as e:
        logging.error(f"Minus error: {e}")

# /list कमांड
async def list_balances(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    await update.message.delete()
    await update_pinned_list(update.effective_chat.id, context)

# /reset कमांड (टेबल नंबर को वापस 1 पर सेट करने के लिए)
async def reset_table_counter(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        return
    chat_id = update.effective_chat.id
    cursor.execute(
        "INSERT OR REPLACE INTO settings (chat_id, pin_msg_id, table_counter) VALUES (?, (SELECT pin_msg_id FROM settings WHERE chat_id = ?), 1)",
        (chat_id, chat_id),
    )
    conn.commit()
    await update.message.delete()
    msg = await context.bot.send_message(chat_id, "🔄 टेबल नंबर वापस **1** से रीसेट कर दिया गया है।", parse_mode="Markdown")
    # 3 सेकंड बाद सूचना मैसेज हटा दें
    import asyncio
    await asyncio.sleep(3)
    await msg.delete()

# टेबल लगाना (@user1 @user2 amount)
async def handle_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return

    await track_user(update, context)

    if not await is_admin(update, context):
        return

    text = update.message.text.strip()
    match = re.match(r"^@(\w+)\s+@(\w+)\s+(\d+(?:\.\d+)?)$", text)
    if not match:
        return

    p1_raw, p2_raw, amt_str = match.groups()
    amount = float(amt_str)

    p1_key = p1_raw.lower()
    p2_key = p2_raw.lower()
    upsert_user(p1_key, p1_raw, None, p1_raw)
    upsert_user(p2_key, p2_raw, None, p2_raw)

    chat_id = update.effective_chat.id
    cursor.execute("SELECT table_counter FROM settings WHERE chat_id = ?", (chat_id,))
    row = cursor.fetchone()
    t_id = row if row else 1

    cursor.execute(
        "INSERT OR REPLACE INTO settings (chat_id, pin_msg_id, table_counter) VALUES (?, (SELECT pin_msg_id FROM settings WHERE chat_id = ?), ?)",
        (chat_id, chat_id, t_id + 1),
    )
    conn.commit()

    tables[t_id] = {
        "p1": p1_raw,
        "p2": p2_raw,
        "p1_key": p1_key,
        "p2_key": p2_key,
        "amount": amount,
        "status": "active",
    }

    await update.message.delete()

    table_text = (
        f"🎲 𝑻𝒂𝒃𝒍𝒆 𝑵𝒐. {t_id}\n\n"
        f"(1). @{p1_raw}\n\n"
        f"(2). @{p2_raw}\n\n"
        f"{fmt_num(amount)} ✅ 𝗕𝗘𝗦𝗧 ★ 𝗢𝗙 ★ 𝗟𝗨𝗖𝗞 🎯🎯"
    )

    keyboard = [
        [
            InlineKeyboardButton(f"#win 🏆 ({p1_raw})", callback_data=f"win_{t_id}_1"),
            InlineKeyboardButton(f"#win 🏆 ({p2_raw})", callback_data=f"win_{t_id}_2"),
        ],
        [
            InlineKeyboardButton("cancel this table ❌", callback_data=f"cancel_{t_id}")
        ],
    ]

    await context.bot.send_message(
        chat_id=chat_id,
        text=table_text,
        reply_markup=InlineKeyboardMarkup(keyboard),
    )

# Win और Cancel बटन हैंडलर
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    chat_id = update.effective_chat.id

    member = await context.bot.get_chat_member(chat_id, query.from_user.id)
    if member.status not in ["administrator", "creator"]:
        await query.answer("❌ केवल एडमिन ही इसे दबा सकते हैं!", show_alert=True)
        return

    parts = query.data.split("_")
    action, t_id = parts, int(parts)

    if t_id not in tables or tables[t_id]["status"] != "active":
        await query.answer("⚠️ यह टेबल बंद हो चुकी है।", show_alert=True)
        return

    table = tables[t_id]
    p1, p2, amount = table["p1"], table["p2"], table["amount"]

    if action == "cancel":

