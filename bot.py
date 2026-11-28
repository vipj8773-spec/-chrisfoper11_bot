import logging
import os
import sqlite3
from threading import Thread
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

BOT_TOKEN = os.environ.get("BOT_TOKEN")

app = Flask(__name__)

@app.route("/")
def home():
    return "Ludo Table Bot is Alive!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

conn = sqlite3.connect("ludo_bot.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute(
    "CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, username TEXT, name TEXT, balance INTEGER DEFAULT 0)"
)
try:
    cursor.execute("ALTER TABLE users ADD COLUMN username TEXT")
except sqlite3.OperationalError:
    pass
conn.commit()

tables = {}
table_counter = 1

def save_user(user):
    if not user or user.is_bot:
        return
    uname = user.username.lower() if user.username else None
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (user.id,))
    row = cursor.fetchone()
    if row is None:
        cursor.execute(
            "INSERT INTO users (user_id, username, name, balance) VALUES (?, ?, ?, 0)",
            (user.id, uname, user.first_name),
        )
    else:
        cursor.execute(
            "UPDATE users SET username=?, name=? WHERE user_id=?",
            (uname, user.first_name, user.id),
        )
    conn.commit()

def get_balance(user_id, name="Player", username=None):
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    if row is None:
        uname = username.lower() if username else None
        cursor.execute(
            "INSERT INTO users (user_id, username, name, balance) VALUES (?, ?, ?, 0)",
            (user_id, uname, name),
        )
        conn.commit()
        return 0
    return row[0]

def update_balance(user_id, amount, name="Player"):
    current = get_balance(user_id, name)
    new_bal = max(0, current + amount)
    cursor.execute(
        "UPDATE users SET balance=?, name=? WHERE user_id=?",
        (new_bal, name, user_id),
    )
    conn.commit()
    return new_bal

def find_user_by_username(username_str):
    clean = username_str.lstrip("@").lower()
    cursor.execute("SELECT user_id, name FROM users WHERE username=?", (clean,))
    return cursor.fetchone()

async def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int) -> bool:
    try:
        member = await context.bot.get_chat_member(update.effective_chat.id, user_id)
        return member.status in ["administrator", "creator"]
    except Exception:
        return False

async def track_users(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user:
        save_user(update.effective_user)
    if update.message and update.message.reply_to_message:
        save_user(update.message.reply_to_message.from_user)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    save_user(user)
    bal = get_balance(user.id, user.first_name, user.username)
    await update.message.reply_text(
        f"👤 **{user.first_name}**\n💰 आपका बैलेंस: **{bal}**",
        parse_mode="Markdown",
    )

async def check_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    save_user(update.effective_user)
    if update.message.reply_to_message:
        target = update.message.reply_to_message.from_user
        save_user(target)
        bal = get_balance(target.id, target.first_name, target.username)
        await update.message.reply_text(
            f"👤 **{target.first_name}** का कुल बैलेंस: **{bal}**",
            parse_mode="Markdown",
        )
        return

    if context.args and context.args[0].startswith("@"):
        found = find_user_by_username(context.args[0])
        if found:
            bal = get_balance(found[0], found[1])
            await update.message.reply_text(
                f"👤 **{found[1]}** ({context.args[0]}) का कुल बैलेंस: **{bal}**",
                parse_mode="Markdown",
            )
        else:
            await update.message.reply_text("❌ यह यूज़र अभी बॉट के रिकॉर्ड में नहीं है।")
        return

    user = update.effective_user
    bal = get_balance(user.id, user.first_name, user.username)
    await update.message.reply_text(
        f"👤 **{user.first_name}**\n💰 आपका बैलेंस: **{bal}**",
        parse_mode="Markdown",
    )

def resolve_target_and_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.reply_to_message:
        if not context.args:
            return None, None, None
        try:
            amount = int(context.args[0])
            target = update.message.reply_to_message.from_user
            save_user(target)
            return target.id, target.first_name, amount
        except ValueError:
            return None, None, None

    if len(context.args) >= 2:
        user_arg = context.args[0]
        try:
            amount = int(context.args[1])
        except ValueError:
            return None, None, None

        if update.message.entities:
            for ent in update.message.entities:
                if ent.type == "text_mention" and ent.user:
                    save_user(ent.user)
                    return ent.user.id, ent.user.first_name, amount

        if user_arg.startswith("@"):
            found = find_user_by_username(user_arg)
            if found:
                return found[0], found[1], amount
            return "NOT_FOUND", user_arg, amount

    return None, None, None

async def add_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == "private":
        return
    save_user(update.effective_user)
    if not await is_admin(update, context, update.effective_user.id):
        await update.message.reply_text("❌ यह कमांड सिर्फ एडमिन के लिए है।")
        return

    target_id, target_name, amount = resolve_target_and_amount(update, context)

    if target_id == "NOT_FOUND":
        await update.message.reply_text(
            f"❌ **{target_name}** का रिकॉर्ड नहीं मिला। कृपया उनसे ग्रुप में एक बार कोई मैसेज करने को कहें या उनके मैसेज पर रिप्लाई करके `/add {amount}` लिखें।",
            parse_mode="Markdown",
        )
        return

    if target_id is None or amount is None or amount <= 0:
        await update.message.reply_text(
            "⚠️ सही तरीका:\n• `/add @tiger 100`\n• या मैसेज पर रिप्लाई करके `/add 100`",
            parse_mode="Markdown",
        )
        return

    new_bal = update_balance(target_id, amount, target_name)
    await update.message.reply_text(
        f"✅ **{target_name}** के खाते में **{amount}** जोड़े गए।\n💰 नया बैलेंस: **{new_bal}**",
        parse_mode="Markdown",
    )

async def minus_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == "private":
        return
    save_user(update.effective_user)
    if not await is_admin(update, context, update.effective_user.id):
        await update.message.reply_text("❌ यह कमांड सिर्फ एडमिन के लिए है।")
        return

    target_id, target_name, amount = resolve_target_and_amount(update, context)

    if target_id == "NOT_FOUND":
        await update.message.reply_text(
            f"❌ **{target_name}** का रिकॉर्ड नहीं मिला। कृपया उनके मैसेज पर रिप्लाई करके `/minus {amount}` लिखें।",
            parse_mode="Markdown",
        )
        return

    if target_id is None or amount is None or amount <= 0:
        await update.message.reply_text(
            "⚠️ सही तरीका:\n• `/minus @golu 100`\n• या मैसेज पर रिप्लाई करके `/minus 100`",
            parse_mode="Markdown",
        )
        return

    new_bal = update_balance(target_id, -amount, target_name)
    await update.message.reply_text(
        f"✅ **{target_name}** के खाते से **{amount}** काटे गए।\n💰 नया बैलेंस: **{new_bal}**",
        parse_mode="Markdown",
    )

async def create_table(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == "private":
        return
    global table_counter
    save_user(update.effective_user)

    # केवल एडमिन ही टेबल लगा सकेगा
    if not await is_admin(update, context, update.effective_user.id):
        await update.message.reply_text("❌ टेबल सिर्फ एडमिन लगा सकते हैं।")
        return

    # फॉर्मेट चेक: /table @user1 @user2 100
    if len(context.args) < 3:
        await update.message.reply_text(
            "⚠️ सही तरीका:\n`/table @player1 @player2 100`",
            parse_mode="Markdown",
        )
        return

    # रकम निकालें (पहले या आखिरी आर्ग्यूमेंट में से)
    amount = None
    user_args = []
    for arg in context.args:
        if arg.isdigit():
            amount = int(arg)
        else:
            user_args.append(arg)

    if amount is None or amount <= 0 or len(user_args) < 2:
        await update.message.reply_text(
            "❌ कृपया सही यूज़रनेम और रकम लिखें।\nउदाहरण: `/table @player1 @player2 100`",
            parse_mode="Markdown",
        )
        return

    # दोनों खिलाड़ियों को डेटाबेस या मेंशन से ढूंढें
    players = []
    if update.message.entities:
        for ent in update.message.entities:
            if ent.type == "text_mention" and ent.user and not ent.user.is_bot:
                save_user(ent.user)
                players.append((ent.user.id, ent.user.first_name))

    for u_arg in user_args:
        if len(players) >= 2:
            break
        if u_arg.startswith("@"):
            found = find_user_by_username(u_arg)
            if found:
                if not any(p[0] == found[0] for p in players):
                    players.append((found[0], found[1]))
            else:
