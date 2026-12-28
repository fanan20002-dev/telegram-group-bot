import asyncio
import sqlite3
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock

import bot_rating as ratings


def test_rating_is_editable_and_count_is_unique():
    db = sqlite3.connect(":memory:")
    ratings.initialize(db)
    ratings.initialize(db)
    assert ratings.aggregates(db) == (0, None, {})
    ratings.save(db,101,5)
    ratings.save(db,102,3)
    assert ratings.aggregates(db) == (2,4,{3:1,5:1})
    ratings.save(db,101,1)
    ratings.save(db,101,1)
    assert ratings.aggregates(db) == (2,2,{1:1,3:1})
    assert "لا يوجد" not in ratings.summary(db)[0]
    for a in [(0,4),(101,0),(102,6),(101,True),("102",4)]:
        try:
            ratings.save(db,*a)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid rating accepted")
    assert ratings.aggregates(db) == (2,2,{1:1,3:1})


def test_private_rating_callbacks_and_aggregate_owner_view():
    db = sqlite3.connect(":memory:")
    ratings.initialize(db)
    answer = AsyncMock()
    async def press(uid,action,ctype="private",chatid=None):
        q = Obj(data=ratings.PREFIX+action,message=Obj(text=""),
                edit_message_text=AsyncMock())
        send = AsyncMock()
        u = Obj(callback_query=q,effective_user=Obj(id=uid),
                effective_chat=Obj(type=ctype,id=uid if chatid is None else chatid),
                effective_message=Obj(reply_text=send))
        await ratings.callback(db,u,private_type="private",is_owner=lambda x:x==1,
                               keyboard=lambda x:x,button=lambda text,**kw:Obj(text=text,**kw),answer=answer)
        return q,send
    async def run():
        for chat_type,chat_id in (("group",-1),("private",101)):
            await press(100,"score:5",chat_type,chat_id)
        await press(100,"score:50")
        assert ratings.aggregates(db)[0] == 0
        q,send = await press(100,"open")
        send.assert_awaited_once()
        assert "عدد المقيّمين: ٠" in send.await_args.args[0]
        q,send = await press(100,"score:4")
        assert "عدد المقيّمين: ١" in q.edit_message_text.await_args.args[0]
        assert "المتوسط: ٤٫٠ من ٥" in q.edit_message_text.await_args.args[0]
        q,_ = await press(100,"owner")
        q.edit_message_text.assert_not_awaited()
        q,_ = await press(1,"owner")
        result = q.edit_message_text.await_args.args[0]
        assert "عدد المقيّمين: ١" in result and "٤ ★: ١" in result
        assert "100" not in result and "١٠٠" not in result
    asyncio.run(run())

def test_each_choice_shows_its_exact_stars_and_keeps_selected_stars():
    db=sqlite3.connect(":memory:")
    ratings.initialize(db)
    text, rows = ratings.member_card(db, 999, lambda x:x, lambda text, **kw: Obj(text=text, **kw))
    assert "٥ نجوم أعلى تقييم" in text
    assert len(rows) == 6 and all(len(row)==1 for row in rows)
    for n,row in zip(range(5,0,-1),rows):
        assert row[0].text.count(ratings.STAR) == n
        assert row[0].callback_data == f"{ratings.PREFIX}score:{n}"
    assert rows[-1][0].callback_data == ratings.PREFIX+"refresh"
    ratings.save(db,999,5)
    ratings.save(db,999,3)
    updated, rows = ratings.member_card(db, 999, lambda x:x, lambda text, **kw: Obj(text=text, **kw))
    assert "عدد المقيّمين: ١" in updated
    assert "تقييمك الحالي: ٣ من ٥  ⭐⭐⭐" in updated
    assert rows[2][0].text.count(ratings.STAR) == 3 and "✓" in rows[2][0].text
    assert sum("✓" in row[0].text for row in rows)==1


def test_refresh_updates_old_buttons_when_statistics_text_is_unchanged():
    db=sqlite3.connect(":memory:")
    ratings.initialize(db)
    keyboard=lambda rows: rows
    button=lambda text, **kw: Obj(text=text, **kw)
    text, markup=ratings.member_card(db, 123, keyboard, button)
    q=Obj(data=ratings.PREFIX+"refresh", message=Obj(text=text, reply_markup=[["old"]]),
          edit_message_text=AsyncMock())
    u=Obj(callback_query=q,effective_chat=Obj(type="private",id=123),effective_user=Obj(id=123))
    asyncio.run(ratings.callback(db,u,private_type="private",is_owner=lambda _:False,
                                 keyboard=keyboard,button=button,answer=AsyncMock()))
    assert q.edit_message_text.await_args.kwargs["reply_markup"]==markup
    q.edit_message_text.reset_mock()
    q.message.reply_markup=markup
    asyncio.run(ratings.callback(db,u,private_type="private",is_owner=lambda _:False,
                                 keyboard=keyboard,button=button,answer=AsyncMock()))
    q.edit_message_text.assert_not_awaited()
