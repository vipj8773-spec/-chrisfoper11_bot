import logging
import os
import sqlite3
from threading import Thread
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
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
cursor.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, name TEXT, username TEXT, balance INTEGER DEFAULT 0)")

try:
    cursor.execute("ALTER TABLE users ADD COLUMN username TEXT")
except sqlite3.OperationalError:
    pass
conn.commit()

tables = {}
table_counter = 1

def save_user_info(user):
    if not user:
        return
    uname = user.username.lower() if user.username else None
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (user.id,))
    row = cursor.fetchone()
    if row is None:
        cursor.execute("INSERT INTO users (user_id, name, username, balance) VALUES (?, ?, ?, 0)", (user.id, user.first_name, uname))
    else:
        cursor.execute("UPDATE users SET name=?, username=? WHERE user_id=?", (user.first_name, uname, user.id))
    conn.commit()

def get_user_by_username(username):
    clean_uname = username.lstrip("@").lower()
    cursor.execute("SELECT user_id, name, balance FROM users WHERE username=?", (clean_uname,))
    return cursor.fetchone()

def get_balance(user_id, name="Player", username=None):
    uname = username.lower() if username else None
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    if row is None:
        cursor.execute("INSERT INTO users (user_id, name, username, balance) VALUES (?, ?, ?, 0)", (user_id, name, uname))
        conn.commit()
        return 0
    return row

def update_balance(user_id, amount, name="Player", username=None):
    current = get_balance(user_id, name, username)
    new_bal = current + amount
    if username:
        cursor.execute("UPDATE users SET balance=?, name=?, username=? WHERE user_id=?", (new_bal, name, username.lower(), user_id))
    else:
        cursor.execute("UPDATE users SET balance=?, name=? WHERE user_id=?", (new_bal, name, user_id))
    conn.commit()
    return new_bal

async def track_users(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user:
        save_user_info(update.effective_user)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    save_user_info(user)
    bal = get_balance(user.id, user.first_name, user.username)
    text = (
        f"🎲 **Ludo Table Bot में स्वागत है, {user.first_name}!**\n\n"
        f"💰 आपका बैलेंस: **{bal}**\n\n"
        f"**कमांड्स:**\n"
        f"• `/table 100` - नई टेबल लगाएं\n"
        f"• `/bal` या `/bal @user` - बैलेंस देखें\n"
        f"• `/add 500` या `/add @user 500` - (एडमिन) बैलेंस जोड़ें\n"
        f"• `/minus 500` या `/minus @user 500` - (एडमिन) बैलेंस काटें"
    )
    await update.message.reply_text(text, parse_mode="Markdown")

async def check_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    save_user_info(update.effective_user)
    if update.message.reply_to_message:
        target = update.message.reply_to_message.from_user
        save_user_info(target)
        bal = get_balance(target.id, target.first_name, target.username)
        await update.message.reply_text(f"👤 **{target.first_name}** का कुल बैलेंस: **{bal}**", parse_mode="Markdown")
    elif context.args and context.args.startswith("@"):
        user_data = get_user_by_username(context.args)
        if not user_data:
            await update.message.reply_text("❌ यह यूजर डेटाबेस में नहीं मिला। पहले उनसे ग्रुप में कोई मैसेज भेजने को कहें।")
            return
        await update.message.reply_text(f"👤 **{user_data}** का कुल बैलेंस: **{user_data}**", parse_mode="Markdown")
    else:
        target = update.effective_user
        bal = get_balance(target.id, target.first_name, target.username)
        await update.message.reply_text(f"👤 **{target.first_name}** का कुल बैलेंस: **{bal}**", parse_mode="Markdown")

async def add_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    member = await context.bot.get_chat_member(update.effective_chat.id, update.effective_user.id)
    if member.status not in ["administrator", "creator"]:
        await update.message.reply_text("❌ यह कमांड सिर्फ एडमिन के लिए है।")
        return

    # तरीका 1: रिप्लाई करके (/add 100)
    if update.message.reply_to_message and context.args:
        try:
            amount = int(context.args)
            if amount <= 0:
                raise ValueError
            target = update.message.reply_to_message.from_user
            save_user_info(target)
            new_bal = update_balance(target.id, amount, target.first_name, target.username)
            await update.message.reply_text(f"✅ **{target.first_name}** के खाते में **{amount}** जोड़े गए।\n💰 नया बैलेंस: **{new_bal}**", parse_mode="Markdown")
            return
        except ValueError:
            await update.message.reply_text("❌ कृपया सही नंबर लिखें।")
            return

    # तरीका 2: सीधे यूजरनेम लिखकर (/add @riya 100)
    if len(context.args) >= 2 and context.args.startswith("@"):
        try:
            username = context.args
            amount = int(context.args)
            if amount <= 0:
                raise ValueError
            user_data = get_user_by_username(username)
            if not user_data:
                await update.message.reply_text(f"❌ **{username}** डेटाबेस में नहीं मिला! पहले उनसे ग्रुप में एक बार मैसेज करने को कहें या उनके मैसेज पर रिप्लाई करके `/add {amount}` लिखें।", parse_mode="Markdown")
                return
            t_id, t_name, _ = user_data
            new_bal = update_balance(t_id, amount, t_name, username.lstrip("@"))
            await update.message.reply_text(f"✅ **{t_name}** ({username}) के खाते में **{amount}** जोड़े गए।\n💰 नया बैलेंस: **{new_bal}**", parse_mode="Markdown")
            return
        except ValueError:
            await update.message.reply_text("❌ कृपया सही नंबर लिखें। उदाहरण: `/add @riya 100`", parse_mode="Markdown")
            return

    await update.message.reply_text("⚠️ उपयोग: किसी के मैसेज पर रिप्लाई करके `/add 100` लिखें या `/add @username 100` लिखें।", parse_mode="Markdown")

async def minus_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    member = await context.bot.get_chat_member(update.effective_chat.id, update.effective_user.id)
    if member.status not in ["administrator", "creator"]:
        await update.message.reply_text("❌ यह कमांड सिर्फ एडमिन के लिए है।")
        return

    # तरीका 1: रिप्लाई करके (/minus 100)
    if update.message.reply_to_message and context.args:
        try:
            amount = int(context.args)
            if amount <= 0:
                raise ValueError
            target = update.message.reply_to_message.from_user
            save_user_info(target)
            new_bal = update_balance(target.id, -amount, target.first_name, target.username)
            await update.message.reply_text(f"✅ **{target.first_name}** के खाते से **{amount}** घटाए (minus) गए।\n💰 नया बैलेंस: **{new_bal}**", parse_mode="Markdown")
            return
        except ValueError:
            await update.message.reply_text("❌ कृपया सही नंबर लिखें।")
            return

    # तरीका 2: सीधे यूजरनेम लिखकर (/minus @riya 100)
    if len(context.args) >= 2 and context.args.startswith("@"):
        try:
            username = context.args
            amount = int(context.args)
            if amount <= 0:
                raise ValueError
            user_data = get_user_by_username(username)
            if not user_data:
                await update.message.reply_text(f"❌ **{username}** डेटाबेस में नहीं मिला! पहले उनसे ग्रुप में एक बार मैसेज करने को कहें या उनके मैसेज पर रिप्लाई करके `/minus {amount}` लिखें।", parse_mode="Markdown")
                return
            t_id, t_name, _ = user_data
            new_bal = update_balance(t_id, -amount, t_name, username.lstrip("@"))
            await update.message.reply_text(f"✅ **{t_name}** ({username}) के खाते से **{amount}** घटाए (minus) गए।\n💰 नया बैलेंस: **{new_bal}**", parse_mode="Markdown")
            return
        except ValueError:
            await update.message.reply_text("❌ कृपया सही नंबर लिखें। उदाहरण: `/minus @riya 100`", parse_mode="Markdown")
            return

    await update.message.reply_text("⚠️ उपयोग: किसी के मैसेज पर रिप्लाई करके `/minus 100` लिखें या `/minus @username 100` लिखें।", parse_mode="Markdown")

async def create_table(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global table_counter
    user = update.effective_user
    save_user_info(user)
    if not context.args:
        await update.message.reply_text("⚠️ कृपया रकम लिखें। उदाहरण: `/table 100`", parse_mode="Markdown")
        return
    try:
        amount = int(context.args)
        if amount <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ कृपया सही रकम लिखें।")
        return

    bal = get_balance(user.id, user.first_name, user.username)
    if bal < amount:
        await update.message.reply_text(f"❌ आपका बैलेंस कम है! टेबल के लिए **{amount}** चाहिए, आपके पास **{bal}** हैं।", parse_mode="Markdown")
        return

    t_id = table_counter
    table_counter += 1
    tables[t_id] = {"p1": user.id, "p1_name": user.first_name, "p2": None, "p2_name": None, "amount": amount, "active": True}

    keyboard = [
