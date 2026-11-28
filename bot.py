ᎷᎡ᭄➳߷☠︎︎☠︎︎ 𒆜Chͥriͣsͫtopher𒆜:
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
    filters,
    ContextTypes,
)

# लॉगिंग सेटअप
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)

# Render की Environment Variable से BOT_TOKEN उठाएं
BOT_TOKEN = os.environ.get("BOT_TOKEN")

# Render और पिंगर वेबसाइट (UptimeRobot) के लिए वेब सर्वर
app = Flask(name)

@app.route("/")
def home():
    return "Ludo Table Bot is Alive and Running!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

# डेटाबेस (बैलेंस और रिकॉर्ड के लिए)
conn = sqlite3.connect("ludo_bot.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute(
    "CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, name TEXT, balance INTEGER DEFAULT 0)"
)
conn.commit()

# एक्टिव टेबल स्टोर करने के लिए
tables = {}
table_counter = 1

def get_balance(user_id, name="Player"):
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    if row is None:
        cursor.execute(
            "INSERT INTO users (user_id, name, balance) VALUES (?, ?, 0)",
            (user_id, name),
        )
        conn.commit()
        return 0
    return row

def update_balance(user_id, amount, name="Player"):
    current = get_balance(user_id, name)
    new_bal = current + amount
    cursor.execute(
        "UPDATE users SET balance=?, name=? WHERE user_id=?",
        (new_bal, name, user_id),
    )
    conn.commit()
    return new_bal

# /start और /help कमांड
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    bal = get_balance(user.id, user.first_name)
    text = (
        f"🎲 Ludo Table Bot में स्वागत है, {user.first_name}!\n\n"
        f"💰 आपका बैलेंस: {bal}\n\n"
        f"कमांड्स:\n"
        f"• /table 100 - 100 की नई टेबल लगाएं\n"
        f"• /bal - अपना बैलेंस देखें\n"
        f"• /add 500 - (सिर्फ एडमिन) किसी के मैसेज पर रिप्लाई करके बैलेंस जोड़ें\n"
        f"• /cut 500 - (सिर्फ एडमिन) किसी के मैसेज पर रिप्लाई करके बैलेंस काटें"
    )
    await update.message.reply_text(text, parse_mode="Markdown")

# बैलेंस चेक करें (/bal)
async def check_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    target = update.message.reply_to_message.from_user if update.message.reply_to_message else update.effective_user
    bal = get_balance(target.id, target.first_name)
    await update.message.reply_text(
        f"👤 {target.first_name} का कुल बैलेंस: {bal}", parse_mode="Markdown"
    )

# एडमिन द्वारा बैलेंस जोड़ना (/add)
async def add_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user
    member = await context.bot.get_chat_member(chat_id, user.id)
    if member.status not in ["administrator", "creator"]:
        await update.message.reply_text("❌ यह कमांड सिर्फ ग्रुप एडमिन के लिए है।")
        return

    if not update.message.reply_to_message or not context.args:
        await update.message.reply_text("⚠️ उपयोग: किसी यूज़र के मैसेज पर रिप्लाई करके /add 100 लिखें।", parse_mode="Markdown")
        return

    try:
        amount = int(context.args)
        target = update.message.reply_to_message.from_user
        new_bal = update_balance(target.id, amount, target.first_name)
        await update.message.reply_text(
            f"✅ {target.first_name} के खाते में {amount} जोड़ दिए गए।\n💰 नया बैलेंस: {new_bal}",
            parse_mode="Markdown",
        )
    except ValueError:
        await update.message.reply_text("❌ कृपया सही नंबर लिखें।")

# एडमिन द्वारा बैलेंस काटना (/cut)
async def cut_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user
    member = await context.bot.get_chat_member(chat_id, user.id)
    if member.status not in ["administrator", "creator"]:
        await update.message.reply_text("❌ यह कमांड सिर्फ ग्रुप एडमिन के लिए है।")
        return

    if not update.message.reply_to_message or not context.args:
        await update.message.reply_text("⚠️ उपयोग: किसी यूज़र के मैसेज पर रिप्लाई करके /cut 100 लिखें।", parse_mode="Markdown")
        return

    try:
        amount = int(context.args)
        target = update.message.reply_to_message.from_user
        new_bal = update_balance(target.id, -amount, target.first_name)
        await update.message.reply_text(
            f"✅ {target.first_name} के खाते से {amount} काट लिए गए।\n💰 नया बैलेंस: {new_bal}",
            parse_mode="Markdown",
        )
    except ValueError:
        await update.message.reply_text("❌ कृपया सही नंबर लिखें।")

# नई टेबल लगाना (/table)
async def create_table(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global table_counter
    chat_id = update.effective_chat.id
    user = update.effective_user

    if not context.args:
        await update.message.reply_text("⚠️ कृपया रकम लिखें। उदाहरण: /table 100", parse_mode="Markdown")
        return

    try:
        amount = int(context.args)
        if amount <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ कृपया सही रकम लिखें।")
        return

    bal = get_balance(user.id, user.first_name)
    if bal < amount:
        await update.message.reply_text(
            f"❌ आपका बैलेंस कम है! टेबल लगाने के लिए {amount} चाहिए, आपके पास {bal} हैं।",
            parse_mode="Markdown",
        )
        return

    t_id = table_counter
    table_counter += 1

    tables[t_id] = {
        "p1": user.id,
        "p1_name": user.first_name,
        "p2": None,
        "p2_name": None,
        "amount": amount,
        "active": True,
    }

    keyboard = [
        [InlineKeyboardButton("✅ Join Table (खेलें)", callback_data=f"join_{t_id}")],
        [InlineKeyboardButton("❌ Cancel Table", callback_data=f"cancel_{t_id}")],
    ]

    table_text = (
        f"🆕 नई Ludo Table #{t_id}\n\n"
        f"👤 खिलाड़ी 1: {user.first_name}\n"
        f"💰 टेबल रकम: {amount}\n\n"
        f"खेलने के लिए नीचे Join Table दबाएं 👇"
    )

    await context.bot.send_message(
        chat_id=chat_id,
        text=table_text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown",
    )

# Join, Win और Cancel बटन हैंडलर
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    chat_id = update.effective_chat.id
    user = query.from_user

    parts = query.data.split("_")
    action, t_id = parts, int(parts)

    if t_id not in tables or not tables[t_id]["active"]:
        await query.answer("⚠️ यह टेबल बंद हो चुकी है!", show_alert=True)
        return

    table = tables[t_id]
    p1, p2, amount = table["p1"], table["p2"], table["amount"]

    # 1. दूसरा खिलाड़ी टेबल जॉइन करे
    if action == "join":
        if user.id == p1:
            await query.answer("⚠️ आप अपनी ही टेबल जॉइन नहीं कर सकते!", show_alert=True)
            return
        if p2 is not None:
            await query.answer("❌ यह टेबल पहले ही फुल हो चुकी है!", show_alert=True)
            return

        bal2 = get_balance(user.id, user.first_name)
        bal1 = get_balance(p1, table["p1_name"])

        if bal2 < amount:
            await query.answer(f"❌ आपके पास पर्याप्त बैलेंस ({amount}) नहीं है!", show_alert=True)
            return
        if bal1 < amount:
            await query.answer("❌ पहले खिलाड़ी का बैलेंस कम हो गया है!", show_alert=True)
            return

        # दोनों के खाते से रकम होल्ड (काट) करें
        update_balance(p1, -amount, table["p1_name"])
        update_balance(user.id, -amount, user.first_name)

        table["p2"] = user.id
        table["p2_name"] = user.first_name

keyboard = [
            [
                InlineKeyboardButton(f"🏆 {table['p1_name']} Win", callback_data=f"win1_{t_id}"),
                InlineKeyboardButton(f"🏆 {table['p2_name']} Win", callback_data=f"win2_{t_id}"),
            ],
            [InlineKeyboardButton("❌ Cancel Match (एडमिन)", callback_data=f"cancel_{t_id}")],
        ]

        await query.edit_message_text(
            text=(
                f"🔥 मैच शुरू हो गया है! (Table #{t_id})\n\n"
                f"1️⃣ {table['p1_name']} vs 2️⃣ {table['p2_name']}\n"
                f"💰 कुल प्राइज: {amount * 2}\n\n"
                f"गेम पूरा होने के बाद एडमिन विजेता चुनें 👇"
            ),
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown",
        )
        return

    # Win और Cancel बटन सिर्फ एडमिन दबा सकते हैं
    member = await context.bot.get_chat_member(chat_id, user.id)
    if member.status not in ["administrator", "creator"]:
        await query.answer("❌ केवल एडमिन ही यह बटन दबा सकते हैं!", show_alert=True)
        return

    # 2. टेबल कैंसिल करना
    if action == "cancel":
        table["active"] = False
        if p2 is not None:
            update_balance(p1, amount, table["p1_name"])
            update_balance(p2, amount, table["p2_name"])
        await query.edit_message_text(
            text=f"❌ Table #{t_id} को एडमिन द्वारा कैंसिल कर दिया गया है। (बैलेंस वापस कर दिया गया है)",
            parse_mode="Markdown",
        )

    # 3. खिलाड़ी 1 जीते
    elif action == "win1":
        table["active"] = False
        prize = amount * 2
        update_balance(p1, prize, table["p1_name"])
        await query.edit_message_text(
            text=(
                f"🏆 मैच परिणाम (Table #{t_id})\n\n"
                f"🎉 विजेता: {table['p1_name']}\n"
                f"💰 जीती गई रकम: {prize}"
            ),
            parse_mode="Markdown",
        )
