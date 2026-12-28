import asyncio
import sqlite3
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from exam_results import END, START, ExamCard

def update(uid=1, typ="private"):
    return NS(effective_user=NS(id=uid), effective_chat=NS(id=uid, type=typ),
              effective_message=NS(reply_text=AsyncMock()),
              callback_query=NS(answer=AsyncMock(), edit_message_text=AsyncMock()))

def setup():
    db=sqlite3.connect(":memory:")
    db.executescript("""CREATE TABLE watched_groups(chat_id int);
        CREATE TABLE external_group_control(chat_id int,is_external int,enabled int,is_member int);
        INSERT INTO watched_groups VALUES (-10),(-20),(-30),(-40);
        INSERT INTO external_group_control VALUES (-10,0,1,1),(-20,1,1,1),(-30,0,0,1),(-40,0,1,0);""")
    feature=ExamCard(db,1,"https://example.org",lambda:[(n,"") for n in (-10,-20,-30,-40,-50)],retired=False)
    bot = NS(username='testbot',get_me=AsyncMock(return_value=NS(id=101)),
        get_chat_member=AsyncMock(return_value=NS(status="administrator")),
        send_animation=AsyncMock(return_value=NS(message_id=123)),
        send_message=AsyncMock(),edit_message_media=AsyncMock())
    feature.bot=bot
    return db,feature,bot

def test_only_enabled_internal_and_once():
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START-1))
    asyncio.run(feature.send_once(bot,END))
    assert not bot.send_animation.await_count
    asyncio.run(feature.send_once(bot,START))
    args=bot.send_animation.await_args
    assert args.args[0] == -10 and args.kwargs["protect_content"]
    code=db.execute("SELECT code FROM exam_results_2026_deliveries").fetchone()[0]
    assert feature.audience(code)==-10 and feature.state()==(START,0)
    asyncio.run(feature.send_once(bot,START+1))
    assert bot.send_animation.await_count==1

def test_membership_verified_and_external_reclassification_denied():
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START))
    code=db.execute("SELECT code FROM exam_results_2026_deliveries").fetchone()[0]
    bot.get_chat_member.return_value=NS(status="left")
    assert asyncio.run(feature.read(19,code)) is None
    bot.get_chat_member.return_value=NS(status="member")
    assert not asyncio.run(feature.read(20,code))["released"]
    db.execute("UPDATE external_group_control SET is_external=1 WHERE chat_id=-10")
    assert asyncio.run(feature.read(20,code)) is None
    assert asyncio.run(feature.read(20,'invalid')) is None

def test_owner_only_confirmation_and_idempotent_edit():
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START))
    ctx=NS(bot=bot)
    asyncio.run(feature.release(update(2),ctx))
    asyncio.run(feature.release(update(1,'group'),ctx))
    assert not bot.edit_message_media.await_count and feature.state()[1]==0
    owner=update()
    asyncio.run(feature.control(owner,ctx))
    assert bot.edit_message_media.await_count==0 and feature.state()[1]==0
    asyncio.run(feature.release(owner,ctx))
    assert feature.state()[1]>0 and bot.edit_message_media.await_args.kwargs['chat_id']==-10
    assert bot.edit_message_media.await_args.kwargs['message_id']==123
    asyncio.run(feature.release(owner,ctx))
    assert bot.edit_message_media.await_count==1

def test_uncertain_delivery_never_retried():
    db,feature,bot=setup()
    bot.send_animation.side_effect=TimeoutError()
    asyncio.run(feature.send_once(bot,START))
    asyncio.run(feature.send_once(bot,START+1))
    assert bot.send_animation.await_count==1
    code=db.execute("SELECT code FROM exam_results_2026_deliveries").fetchone()[0]
    assert feature.audience(code) is None

def test_existing_caption_updates_as_minutes_and_hours_without_reposting():
    db,feature,bot=setup()
    bot.edit_message_media = AsyncMock()
    asyncio.run(feature.send_once(bot,START))
    for offset in (59,59,60,120,3599,3600,3601):
        assert asyncio.run(feature.refresh_clock_media(bot,START+offset))==0
    edits=bot.edit_message_media.await_args_list
    assert [x.kwargs["message_id"] for x in edits] == [123]*5
    assert [x.kwargs["chat_id"] for x in edits] == [-10]*5
    assert [x.kwargs["media"].caption.split("<code>")[1].split("</code>")[0] for x in edits] == [
        "00:00","00:01","00:02","00:59","01:00"]
    assert bot.send_animation.await_count==1
    assert edits[-1].kwargs["reply_markup"].inline_keyboard[0][0].url.startswith("https://t.me/testbot?start=exam_")

def test_caption_stops_after_release_or_if_group_becomes_external():
    db,feature,bot=setup()
    bot.edit_message_media = AsyncMock()
    asyncio.run(feature.send_once(bot,START))
    asyncio.run(feature.refresh_clock_media(bot,START+60))
    db.execute("UPDATE external_group_control SET is_external=1 WHERE chat_id=-10")
    asyncio.run(feature.refresh_clock_media(bot,START+120))
    assert bot.edit_message_media.await_count==1
    db.execute("UPDATE external_group_control SET is_external=0 WHERE chat_id=-10")
    asyncio.run(feature.release(update(),NS(bot=bot)))
    asyncio.run(feature.refresh_clock_media(bot,START+180))
    assert bot.edit_message_media.await_count==2

def test_caption_resumes_after_rate_limit_without_resend():
    from telegram.error import RetryAfter
    db,feature,bot=setup()
    bot.edit_message_media=AsyncMock(side_effect=[RetryAfter(2),None])
    asyncio.run(feature.send_once(bot,START))
    assert asyncio.run(feature.refresh_clock_media(bot,START+60))==3
    assert asyncio.run(feature.refresh_clock_media(bot,START+120))==0
    assert bot.edit_message_media.await_count==2
    assert bot.send_animation.await_count==1

def test_deleted_card_is_not_revived():
    from telegram.error import BadRequest
    db,feature,bot=setup()
    bot.edit_message_media=AsyncMock(side_effect=BadRequest("Message to edit not found"))
    asyncio.run(feature.send_once(bot,START))
    asyncio.run(feature.refresh_clock_media(bot,START+60))
    asyncio.run(feature.refresh_clock_media(bot,START+120))
    assert bot.edit_message_media.await_count==1
    assert bot.send_animation.await_count==1

def test_picture_contains_real_number_and_uses_one_upload_per_minute():
    from io import BytesIO
    from PIL import Image, ImageChops
    from telegram import InputFile
    from exam_clock_media import card_jpeg, elapsed_label
    assert elapsed_label(60) == "01:00"
    first=Image.open(BytesIO(card_jpeg(29))).convert("RGB")
    second=Image.open(BytesIO(card_jpeg(30))).convert("RGB")
    assert first.size == (1280,720)
    box=ImageChops.difference(first,second).getbbox()
    assert box and 413 <= box[0] < box[2] <= 868 and 330 <= box[1] < box[3] <= 618
    assert any(r>220 and g<140 and b<145 for r,g,b in second.crop((415,332,865,616)).getdata())
    db,feature,bot=setup()
    db.execute("UPDATE external_group_control SET is_external=0 WHERE chat_id=-20")
    bot.edit_message_media=AsyncMock(return_value=NS(animation=NS(file_id="same-animation")))
    asyncio.run(feature.send_once(bot,START))
    asyncio.run(feature.refresh_clock_media(bot,START+60))
    edits=bot.edit_message_media.await_args_list
    assert len(edits)==2
    first_media=edits[0].kwargs["media"]
    assert isinstance(first_media.media,InputFile)
    assert first_media.media.attach_uri.startswith("attach://")
    # Verify the actual PTB wire parameter, not just the constructed object's type.
    from telegram.request._requestparameter import RequestParameter
    wire=RequestParameter.from_input("media",first_media)
    assert wire.value["media"] == first_media.media.attach_uri
    assert first_media.media.attach_name in wire.multipart_data
    assert edits[1].kwargs["media"].media=="same-animation"


def test_animation_caption_fallback_preserves_message_without_repost():
    from telegram.error import BadRequest
    from exam_clock_media import card_gif
    from PIL import Image
    from io import BytesIO
    image=Image.open(BytesIO(card_gif(30)))
    assert image.format=="GIF" and image.n_frames==2
    db,feature,bot=setup()
    bot.edit_message_media=AsyncMock(side_effect=BadRequest("Media invalid"))
    bot.edit_message_caption=AsyncMock()
    asyncio.run(feature.send_once(bot,START))
    asyncio.run(feature.refresh_clock_media(bot,START+60))
    assert bot.send_animation.await_count==1
    assert bot.edit_message_caption.await_args.kwargs["message_id"]==123
    assert "00:01" in bot.edit_message_caption.await_args.kwargs["caption"]

def test_redesign_resets_existing_timer_once_without_sending_any_new_post():
    from exam_results import RESET_FROM, RESET_UNTIL
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START))
    first_reset=RESET_FROM+60
    asyncio.run(feature.refresh_clock_media(bot,first_reset-1))
    assert not feature.reset_once(RESET_FROM-1)
    assert not feature.reset_once(RESET_UNTIL)
    assert feature.reset_once(first_reset)
    assert not feature.reset_once(first_reset+5)
    assert feature.state()==(first_reset,0)
    assert db.execute("SELECT old_start FROM exam_results_2026_owner_reset").fetchone()==(START,)
    asyncio.run(feature.refresh_clock_media(bot,first_reset))
    assert "00:00" in bot.edit_message_media.await_args.kwargs["media"].caption
    asyncio.run(feature.refresh_clock_media(bot,first_reset+120))
    assert "00:02" in bot.edit_message_media.await_args.kwargs["media"].caption
    assert bot.send_animation.await_count==1

def test_redesign_does_not_reset_after_owner_announced():
    from exam_results import RESET_FROM
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START))
    asyncio.run(feature.release(update(),NS(bot=bot)))
    assert not feature.reset_once(RESET_FROM+10)
    assert feature.state()[0]==START

def test_fresh_replacement_sends_zero_to_existing_internal_only_then_deletes_old():
    from exam_results import REBUILD_FROM
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START))
    events=[]
    async def send(chat_id, *a, **kw):
        events.append(("send",chat_id))
        assert kw["protect_content"] and "00:00" in kw["caption"]
        return NS(message_id=500,animation=NS(file_id="fresh-gif"))
    async def delete(chat_id, msg_id, **kw):
        events.append(("delete",chat_id,msg_id))
        return True
    bot.send_animation=AsyncMock(side_effect=send)
    bot.delete_message=AsyncMock(side_effect=delete)
    asyncio.run(feature.rebuild_once(bot,REBUILD_FROM+5))
    asyncio.run(feature.rebuild_once(bot,REBUILD_FROM+75))
    assert events==[("send",-10),("delete",-10,123)]
    assert feature.state()==(REBUILD_FROM+5,0)
    assert db.execute("SELECT message_id FROM exam_results_2026_deliveries").fetchone()==(500,)
    assert db.execute("SELECT phase FROM exam_results_2026_rebuild_posts").fetchone()==("replaced",)
    asyncio.run(feature.refresh_clock_media(bot,REBUILD_FROM+130))
    assert bot.edit_message_media.await_args.kwargs["message_id"]==500
    assert "00:02" in bot.edit_message_media.await_args.kwargs["media"].caption

def test_failed_replacement_preserves_original_and_never_duplicates():
    from exam_results import REBUILD_FROM
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START))
    bot.send_animation=AsyncMock(side_effect=TimeoutError())
    bot.delete_message=AsyncMock()
    asyncio.run(feature.rebuild_once(bot,REBUILD_FROM+5))
    asyncio.run(feature.rebuild_once(bot,REBUILD_FROM+70))
    assert bot.send_animation.await_count==1
    assert bot.delete_message.await_count==0
    assert feature.state()==(START,0)
    assert db.execute("SELECT message_id FROM exam_results_2026_deliveries").fetchone()==(123,)

def test_no_replacement_after_results_or_without_existing_cards():
    from exam_results import REBUILD_FROM, REBUILD_UNTIL
    db,feature,bot=setup()
    bot.delete_message=AsyncMock()
    asyncio.run(feature.rebuild_once(bot,REBUILD_FROM))
    assert bot.send_animation.await_count==0
    asyncio.run(feature.send_once(bot,START))
    asyncio.run(feature.rebuild_once(bot,REBUILD_UNTIL))
    assert bot.send_animation.await_count==1
    asyncio.run(feature.release(update(),NS(bot=bot)))
    asyncio.run(feature.rebuild_once(bot,REBUILD_FROM))
    assert bot.send_animation.await_count==1 and bot.delete_message.await_count==0

def test_retire_only_its_recorded_internal_cards_and_does_not_repost():
    from exam_results import RETIRE_FROM
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START))
    db.execute("INSERT INTO exam_results_2026_deliveries VALUES(-20,'external-untouched','sent',456)")
    db.execute("INSERT INTO exam_results_2026_rebuild_posts VALUES(-10,99,123,'cleanup_pending_for_owner')")
    db.execute("INSERT INTO exam_results_2026_rebuild_posts VALUES(-20,98,456,'cleanup_pending_for_owner')")
    bot.delete_message=AsyncMock(return_value=True)
    feature.retired=True
    asyncio.run(feature.remove_old_cards(bot,RETIRE_FROM+5))
    asyncio.run(feature.remove_old_cards(bot,RETIRE_FROM+10))
    assert [(x.kwargs["chat_id"],x.kwargs["message_id"]) for x in bot.delete_message.await_args_list]==[(-10,99),(-10,123)]
    assert bot.send_animation.await_count==1
    assert db.execute("SELECT phase FROM exam_results_2026_deliveries WHERE chat_id=-20").fetchone()==("sent",)
    assert db.execute("SELECT phase FROM exam_results_2026_deliveries WHERE chat_id=-10").fetchone()==("withdrawn",)

def test_retire_disables_old_launch_view_state_and_owner_confirmation():
    from unittest.mock import Mock
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START))
    code=db.execute("SELECT code FROM exam_results_2026_deliveries WHERE chat_id=-10").fetchone()[0]
    feature.retired=True
    h=NS(_json=Mock())
    assert feature.serve(h,"/exam-results/")
    h._json.assert_called_once()
    assert h._json.call_args.args[0]==410
    verify=Mock()
    feature.api(h,verify,"unused"); verify.assert_not_called()
    assert feature.audience(code) is None
    assert asyncio.run(feature.read(1,code)) is None
    owner=update()
    asyncio.run(feature.release(owner,NS(bot=bot)))
    assert feature.state()[1]==0 and bot.edit_message_media.await_count==0
    asyncio.run(feature.refresh_clock_media(bot,START+60))
    assert bot.edit_message_media.await_count==0

def test_retire_handles_already_deleted_card_once():
    from telegram.error import BadRequest
    from exam_results import RETIRE_FROM, RETIRE_UNTIL
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START))
    feature.retired=True
    bot.delete_message=AsyncMock(side_effect=BadRequest("Message to delete not found"))
    asyncio.run(feature.remove_old_cards(bot,RETIRE_UNTIL))
    assert bot.delete_message.await_count==0
    asyncio.run(feature.remove_old_cards(bot,RETIRE_FROM))
    asyncio.run(feature.remove_old_cards(bot,RETIRE_FROM+20))
    assert bot.delete_message.await_count==1
    assert db.execute("SELECT result FROM exam_results_2026_removals").fetchone()==("already_absent",)
