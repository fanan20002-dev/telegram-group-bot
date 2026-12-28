"""One editable rating per Telegram account, with aggregate-only reporting."""

DIGITS = str.maketrans("0123456789.", "٠١٢٣٤٥٦٧٨٩٫")
LABEL = "⭐ تقييمك يهمّنا لتطوير البوت"
PREFIX = "bot_rating:"
STAR = "⭐"


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS bot_ratings(
        user_id INTEGER PRIMARY KEY CHECK(user_id > 0),
        score INTEGER NOT NULL CHECK(score BETWEEN 1 AND 5)
    )""")
    db.commit()


def save(db, uid, score):
    if type(uid) is not int or uid <= 0 or type(score) is not int or score not in range(1,6):
        raise ValueError("Invalid rating")
    db.execute("""INSERT INTO bot_ratings(user_id,score) VALUES (?,?)
                 ON CONFLICT(user_id) DO UPDATE SET score=excluded.score
                 WHERE score<>excluded.score""", (uid,score))
    db.commit()


def aggregates(db):
    votes = dict(db.execute("SELECT score,COUNT(*) FROM bot_ratings GROUP BY score"))
    count = sum(votes.values())
    return count, (sum(score*n for score,n in votes.items())/count if count else None), votes


def summary(db):
    count, mean, votes = aggregates(db)
    average = f"{mean:.1f} من 5".translate(DIGITS) if mean is not None else "لا يوجد تقييم بعد"
    return f"عدد المقيّمين: {str(count).translate(DIGITS)}\nالمتوسط: {average}", votes


def member_card(db, uid, keyboard, button):
    vote = db.execute("SELECT score FROM bot_ratings WHERE user_id=?", (uid,)).fetchone()
    current = vote[0] if vote else None
    stats, _ = summary(db)
    current_label = (f"{str(current).translate(DIGITS)} من ٥  {STAR * current}"
                     if current else "لم تقيّم بعد")
    text = (f"{LABEL}\n\nكيف تقيّم تجربتك؟ ٥ نجوم أعلى تقييم، ونجمة واحدة أقل تقييم.\n"
            "تقدر تعدّل تقييمك في أي وقت، وكل حساب يُحسب مرة واحدة.\n\n"
            f"تقييمك الحالي: {current_label}\n{stats}")
    rows = []
    for n in range(5, 0, -1):
        label = f"{STAR * n}  {str(n).translate(DIGITS)}"
        if n == current:
            label += "  ✓"
        rows.append([button(label, callback_data=f"{PREFIX}score:{n}")])
    rows.append([button("🔄 تحديث العدد", callback_data=PREFIX+"refresh")])
    return text, keyboard(rows)


async def callback(db, update, *, private_type, is_owner, keyboard, button, answer):
    q = update.callback_query
    chat, user = update.effective_chat, update.effective_user
    if not q or not chat or not user or chat.type != private_type or chat.id != user.id:
        if q:
            await answer(q, "قيّم البوت من المحادثة الخاصة.", show_alert=True)
        return

    action = (q.data or "").removeprefix(PREFIX)
    if action == "owner":
        if not is_owner(user.id):
            return await answer(q, "هذه الإحصاءات لمالك البوت فقط.", show_alert=True)
        stats, votes = summary(db)
        lines = "\n".join(f"{n} ★: {votes.get(n,0)}".translate(DIGITS) for n in range(5,0,-1))
        text = f"⭐ تقييمات البوت\n\n{stats}\n\n{lines}"
        markup = keyboard([[button("🔄 تحديث الإحصاءات",callback_data=PREFIX+"owner")],
                           [button("⬅️ لوحة الإدارة",callback_data="home")]])
        await answer(q)
        if getattr(q.message,"text",None) != text:
            await q.edit_message_text(text,reply_markup=markup)
        return
    if action == "open":
        await answer(q)
        text,markup = member_card(db,user.id,keyboard,button)
        await update.effective_message.reply_text(text,reply_markup=markup)
        return
    if action.startswith("score:"):
        score = action[6:]
        if score not in ("1","2","3","4","5"):
            return await answer(q,"اختر رقمًا من ١ إلى ٥.",show_alert=True)
        save(db,user.id,int(score))
        await answer(q,"تم حفظ تقييمك، شكرًا لك.")
    elif action == "refresh":
        await answer(q)
    else:
        return await answer(q,"الخيار غير متاح.",show_alert=True)
    text,markup = member_card(db,user.id,keyboard,button)
    if (getattr(q.message,"text",None) != text
            or getattr(q.message,"reply_markup",None) != markup):
        await q.edit_message_text(text,reply_markup=markup)
