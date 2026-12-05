await dm(context, p1, f"🎲 नई टेबल लगी है:\n\n{msg_text}")
    await dm(context, p2, f"🎲 नई टेबल लगी है:\n\n{msg_text}")
    await update_pin(context, update.effective_chat.id)


async def btn_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not await is_admin(update, context, q.from_user.id):
        await q.answer("❌ सिर्फ एडमिन ही यह बटन दबा सकता है।", show_alert=True)
        return

    await q.answer()
    action, tid_str = q.data.split("|", 1)
    tid = int(tid_str)

    if tid not in tables:
        return

    t = tables.pop(tid)
    p1, p2 = t["p1"], t["p2"]
    p1n, p2n = t["p1n"], t["p2n"]
    amt = t["amt"]
    prize = t["prize"]
    extra_msg = t.get("extra", "")
    amt_line = f"₹{amt} 🎲 {extra_msg}".strip()

    if action == "cancel":
        set_bal(p1, amt)
        set_bal(p2, amt)
        cancel_text = (
            f"TABLE NO {tid} ❌ CANCELLED\n\n"
            f"(1). {p1n}\n\n"
            f"(2). {p2n}\n\n"
            f"{amt_line}\n"
            f"💰 दोनों खिलाड़ियों का ₹{amt} वापस कर दिया गया।"
        )
        await q.edit_message_text(cancel_text)
        await dm(context, p1, f"❌ TABLE NO {tid} कैंसिल हो गई। ₹{amt} वापस जुड़ गए हैं।")
        await dm(context, p2, f"❌ TABLE NO {tid} कैंसिल हो गई। ₹{amt} वापस जुड़ गए हैं।")
        await update_pin(context, update.effective_chat.id)
        return

    if action == "p1":
        win_id, win_name = p1, p1n
        p1_label = f"{p1n} ✅"
        p2_label = p2n
    else:
        win_id, win_name = p2, p2n
        p1_label = p1n
        p2_label = f"{p2n} ✅"

    new_bal = set_bal(win_id, prize)

    win_text = (
        f"TABLE NO {tid}\n\n"
        f"(1). {p1_label}\n\n"
        f"(2). {p2_label}\n\n"
        f"{amt_line}\n\n"
        f"🏆 विजेता: {win_name} ✅\n"
        f"💰 इनाम: ₹{prize} | नया बैलेंस: ₹{new_bal}"
    )

    await q.edit_message_text(win_text)
    await dm(
        context,
        win_id,
        f"🎉 बधाई हो! आप TABLE NO {tid} जीत गए ✅\n💰 इनाम: ₹{prize}\n💳 नया बैलेंस: ₹{new_bal}",
    )
    await update_pin(context, update.effective_chat.id)


if __name__ == "__main__":
    print(f"DEBUG_TOKEN_LEN: {len(BOT_TOKEN)}", flush=True)
    Thread(target=run_web, daemon=True).start()
    time.sleep(2)
    application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("bal", bal_cmd))
    application.add_handler(CommandHandler(["new", "table"], new_cmd))
    application.add_handler(CommandHandler("add", add_cmd))
    application.add_handler(CommandHandler("minus", minus_cmd))
    application.add_handler(CommandHandler("cut", minus_cmd))
    application.add_handler(CallbackQueryHandler(btn_handler))
    application.run_polling(drop_pending_updates=True)
