"""Exercise the Telegram handlers with synthetic updates and isolated storage."""
import asyncio
from datetime import datetime,timezone,timedelta
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from types import SimpleNamespace as NS


class Message(NS):
    def __getattr__(self, key):
        return None

    async def delete(self):
        self.deletions += 1
        return not self.delete_fails


class FakeTelegram:
    id = 999
    username = "example_bot"

    def __init__(self):
        self.sent = []
        self.restricted = []
        self.creators = {}
        self.admin_ids = set()
        self.no_dm = False
        self.no_restrict = False

    async def get_chat_member(self, chat_id, user_id):
        return NS(status=("creator" if self.creators.get(chat_id)==user_id else
                          "administrator" if user_id in self.admin_ids else "member"))

    async def get_chat(self, chat_id):
        from telegram import ChatPermissions
        return NS(permissions=ChatPermissions(can_send_messages=True))

    async def get_chat_administrators(self, chat_id):
        return [NS(status="creator", user=actor(self.creators[chat_id]))]

    async def send_message(self, chat_id, text, **kwargs):
        if self.no_dm and chat_id > 0:
            raise RuntimeError("private chat not started")
        self.sent.append((chat_id, text))

    async def restrict_chat_member(self, **kwargs):
        if self.no_restrict:
            return False
        self.restricted.append(kwargs)
        return True


def actor(uid):
    return NS(id=uid, full_name=f"Member {uid}", username="", is_bot=False)


class MediaPolicyTests(unittest.TestCase):
    def test_handlers(self):
        if not os.getenv("MADAR_MEDIA_SUBPROCESS"):
            with tempfile.TemporaryDirectory() as tmp:
                env = dict(os.environ, DB_PATH=str(Path(tmp) / "test.db"),
                           OWNER_ID="900", BOT_TOKEN="", MADAR_MEDIA_SUBPROCESS="1")
                proc = subprocess.run([os.sys.executable, __file__], env=env,
                                      capture_output=True, text=True, timeout=35)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                return
        asyncio.run(self.exercise())

    async def exercise(self):
        import bot as b
        from group_media_policy import ACTIVATION_KEY, MEDIA_WARNING_LIMIT
        db = b.db
        tg = FakeTelegram()
        groups = [NS(id=-10001, type="supergroup", title="Internal", username=None),
                  NS(id=-10002, type="supergroup", title="External", username=None),
                  NS(id=-10003, type="supergroup", title="Inactive", username=None)]
        internal, external, inactive = groups
        tg.creators.update({internal.id:900, external.id:901})
        for g, ext, active in [(internal,0,1),(external,1,1),(inactive,1,0)]:
            b.register_group(g, actor(987))  # Installer is not necessarily the creator.
            db.execute("UPDATE external_group_control SET is_external=?,enabled=? WHERE chat_id=?",(ext,active,g.id))
            b.set_setting(g.id,"links",False)
            b.set_setting(g.id,"photos",False)
            b.set_setting(g.id,"videos",False)
            table = "external_group_capabilities" if ext else "internal_group_capabilities"
            subtype_date = 'granted_at' if ext else 'updated_at'
            db.execute(f"INSERT OR REPLACE INTO {table}(chat_id,capability,enabled,{subtype_date}) VALUES(?,'protection',0,?)",(g.id,b.now()))
        db.execute("DELETE FROM bot_migrations WHERE migration_key=?",(ACTIVATION_KEY,))
        db.commit()
        b.group_media_policy.activate_existing_groups(db,b.ensure_settings,b.now())
        for g in [internal,external]:
            self.assertFalse(b.external_group_cap_enabled(g.id,"protection"))
            self.assertTrue(all(b.get_settings(g.id)[f] for f in ("links","photos","videos")))
        self.assertFalse(b.get_settings(inactive.id)["links"])
        b.set_setting(external.id,"videos",False)
        b.group_media_policy.activate_existing_groups(db,b.ensure_settings,b.now())
        self.assertFalse(b.get_settings(external.id)["videos"])
        b.set_setting(external.id,"videos",True)

        contexts = {g.id:NS(bot=tg,chat_data={}) for g in groups}
        serial = 0
        async def send(g, uid=501, edited=False, command=False, display=None, **new):
            nonlocal serial
            serial += 1
            user = actor(uid)
            if display:
                user.full_name=display
            msg = Message(from_user=user, message_id=serial, delete_fails=False, deletions=0)
            for key,val in new.items():
                setattr(msg,key,val)
            update = NS(message=msg, effective_message=msg, effective_chat=g, edited_message=msg)
            handler = b.edited_filter if edited else b.command_media_filter if command else b.message_filter
            await handler(update,contexts[g.id])
            return msg
        def count(g, uid=501):
            row = db.execute("SELECT media_violation_count FROM member_violations WHERE chat_id=? AND user_id=?",(g.id,uid)).fetchone()
            return row[0] if row else 0

        self.assertEqual(MEDIA_WARNING_LIMIT,2)
        self.assertEqual((await send(internal,photo=[1],media_group_id="A")).deletions,1)
        self.assertEqual((await send(internal,photo=[2],media_group_id="A")).deletions,1)
        self.assertEqual(count(internal),1)
        self.assertEqual(tg.restricted,[])
        self.assertTrue(any("صورة" in text and "1/2" in text for _,text in tg.sent))
        self.assertEqual((await send(external,text="https://example.org")).deletions,1)
        self.assertEqual(count(external),1)
        self.assertEqual(tg.restricted,[])  # No instant link penalty and no cross-group count.
        self.assertEqual((await send(internal,edited=True,text="https://example.org")).deletions,1)
        self.assertEqual(count(internal),2)
        self.assertEqual(tg.restricted[0]["chat_id"],internal.id)
        self.assertFalse(tg.restricted[0]["permissions"].can_send_messages)
        self.assertTrue(any(cid==900 and "الإنذارين" in text for cid,text in tg.sent))
        self.assertEqual((await send(external,document=NS(mime_type="application/octet-stream",file_name="clip.mp4"))).deletions,1)
        self.assertEqual(count(external),2)
        self.assertEqual(tg.restricted[1]["chat_id"],external.id)
        self.assertTrue(any(cid==901 and "مقطع فيديو" in text for cid,text in tg.sent))
        self.assertFalse(any(cid==987 for cid,_ in tg.sent))
        self.assertEqual((await send(external,uid=502,photo=[1],delete_fails=True)).deletions,1)
        self.assertEqual(count(external,502),0)
        db.execute("INSERT INTO staff_capabilities VALUES(?,?,?,?,?)",(503,"media_links",external.id,900,b.now()))
        db.commit()
        self.assertEqual((await send(external,uid=503,photo=[1])).deletions,0)
        tg.admin_ids.add(504)
        self.assertEqual((await send(external,uid=504,text="https://example.org")).deletions,0)
        self.assertEqual((await send(external,uid=505,sender_chat=NS(id=external.id),photo=[1])).deletions,0)
        self.assertEqual((await send(inactive,uid=506,photo=[1])).deletions,0)
        self.assertEqual((await send(external,uid=507,command=True,text="/help https://example.org")).deletions,1)
        tg.no_dm = True
        await send(external,uid=507,photo=[1])
        self.assertTrue(any(cid==external.id and "tg://user?id=901" in text for cid,text in tg.sent))
        tg.no_restrict = True
        await send(external,uid=508,photo=[1])
        await send(external,uid=508,video=1)
        self.assertTrue(any(cid==external.id and "تعذّر تقييده" in text for cid,text in tg.sent))

        # Abuse is a distinct counter, including when media and ordinary protection are independent.
        await send(external,uid=509,text="أهلًا",display="الاسم الأول")
        await send(external,uid=509,text="أهلًا",display="الاسم الجديد")
        await send(external,uid=509,text="أهلًا",display="الاسم الجديد")
        updates = [t for cid,t in tg.sent if cid==external.id and "تم تحديث بيانات عضو" in t]
        self.assertEqual(len(updates),1)
        self.assertIn("الاسم الأول",updates[0])
        self.assertIn("الاسم الجديد",updates[0])
        tg.no_restrict = tg.no_dm = False
        prior = len(tg.restricted)
        for phrase in ("قليل أدب","كل زق","كلب","حمار","حيوان"):
            self.assertTrue(b.detect_abusive_language(phrase))
        self.assertFalse(b.detect_abusive_language("كلابك وحقولها"))
        event = datetime.now(timezone.utc) - timedelta(minutes=1)
        await send(external,uid=510,text="يا قليل   أدب")
        await send(external,uid=510,edited=True,text="يا حمار")
        self.assertEqual(len(tg.restricted),prior)
        await send(external,uid=510,text="كُــلْ زق",date=event)
        self.assertEqual(len(tg.restricted),prior+1)
        self.assertEqual(count(external,510),0)
        self.assertTrue(any(cid==901 and "ثلاثة إنذارات" in t and "وقت المخالفة" in t for cid,t in tg.sent))
        self.assertTrue(any(cid==external.id and "ألفاظ بذيئة وعدم احترام القروب" in t for cid,t in tg.sent))
        # Owner-requested exception: one exact internal forum only, new link-only counter.
        innovation = NS(id=-10004,type="supergroup",title="👥 ملتقى الابتكار الطلابي",username=None)
        similar = NS(id=-10005,type="supergroup",title="ملتقى الابتكار الطلابي - آخر",username=None)
        external_copy = NS(id=-10006,type="supergroup",title="ملتقى الابتكار الطلابي",username=None)
        for g, ext in ((innovation,0),(similar,0),(external_copy,1)):
            b.register_group(g, actor(987))
            db.execute("UPDATE external_group_control SET is_external=?,enabled=1,is_member=1 WHERE chat_id=?",(ext,g.id))
            db.execute("INSERT OR IGNORE INTO watched_groups(chat_id,title,added_at) VALUES(?,?,?)",(g.id,g.title,b.now()))
            b.set_setting(g.id,"photos",True)
            b.set_setting(g.id,"links",True)
            b.set_setting(g.id,"videos",True)
            contexts[g.id] = NS(bot=tg,chat_data={})
            tg.creators[g.id] = 900 if not ext else 901
        db.commit()
        self.assertEqual(b.group_media_policy.activate_innovation_group(db,b.ensure_settings),innovation.id)
        self.assertFalse(b.group_media_policy.innovation_group(db,similar.id))
        self.assertFalse(b.group_media_policy.innovation_group(db,external_copy.id))
        self.assertTrue(b.get_settings(innovation.id)["links"])
        self.assertFalse(b.get_settings(innovation.id)["photos"])
        self.assertFalse(b.get_settings(innovation.id)["videos"])
        self.assertTrue(b.get_settings(similar.id)["photos"])
        self.assertTrue(b.get_settings(external_copy.id)["photos"])
        tg.creators[innovation.id]=902
        prior=len(tg.restricted)
        b.record_member_violation(innovation.id,actor(530),"نشر صورة بدون صلاحية",media_violation=True)
        b.record_member_violation(innovation.id,actor(530),"نشر صورة بدون صلاحية",media_violation=True)
        for choice in ({"text":"يا حمار"},{"photo":[1]},{"video":1},{"edited":True,"text":"يا حمار"},
                       {"command":True,"text":"/help يا حمار"}):
            self.assertEqual((await send(innovation,uid=530,**choice)).deletions,0)
        self.assertEqual(len(tg.restricted),prior)
        # A failed delete and former photo strikes do not trigger the new penalty.
        await send(innovation,uid=530,text="https://example.org",delete_fails=True)
        self.assertEqual(len(tg.restricted),prior)
        pre_notice=len(tg.sent)
        first=await send(innovation,uid=530,text="https://example.org")
        self.assertEqual(first.deletions,1)
        self.assertEqual(len(tg.restricted),prior)
        self.assertTrue(any(cid==innovation.id and "عند تكرار نشر الروابط سيتم تقييدك عن الكتابة" in text for cid,text in tg.sent[pre_notice:]))
        self.assertFalse(any(cid==900 for cid,_ in tg.sent[pre_notice:]))
        self.assertEqual((await send(innovation,uid=531,text="https://example.org")).deletions,1)
        self.assertEqual(len(tg.restricted),prior)
        edited=await send(innovation,uid=530,edited=True,text="https://example.org")
        self.assertEqual(edited.deletions,1)
        self.assertEqual(len(tg.restricted),prior+1)
        restriction=tg.restricted[-1]
        self.assertEqual(restriction["chat_id"],innovation.id)
        self.assertEqual(restriction["user_id"],530)
        self.assertAlmostEqual((restriction["until_date"]-datetime.now(timezone.utc)).total_seconds(),14*86400,delta=5)
        self.assertTrue(any(cid==900 and "الإنذارين" in text and "رابط" in text for cid,text in tg.sent[pre_notice:]))
        self.assertEqual(db.execute("SELECT innovation_link_count,abuse_count FROM member_violations WHERE chat_id=? AND user_id=530",(innovation.id,)).fetchone(),(2,0))
        self.assertEqual((await send(similar,uid=532,photo=[1])).deletions,1)
        self.assertEqual((await send(external_copy,uid=532,text="يا حمار")).deletions,1)
        self.assertEqual((await send(innovation,uid=504,text="https://example.org")).deletions,0)
        self.assertEqual(b.group_media_policy.activate_innovation_group(db,b.ensure_settings),innovation.id)

        observed = b.moderation_register
        change = NS(chat=external,date=event,old_chat_member=NS(status="member"),
                    new_chat_member=NS(status="kicked",user=actor(520)))
        observed.observe(db,change)
        self.assertTrue(any(row[0]==520 and row[1]=="Member 520" for row in observed.page(db,external.id,"ban")))
        self.assertFalse(any(row[0]==520 for row in observed.page(db,internal.id,"ban")))
        mute_view,_=b.penalty_registry_view(external.id,"External","mute",0)
        self.assertIn("ألفاظ بذيئة وعدم احترام القروب",mute_view)
        self.assertIn(observed.saudi_date(event.isoformat()),mute_view)
        self.assertIn("ID: 510",mute_view)
        self.assertIsNone(await b.penalty_registry_title(tg,987,external.id))  # installer isn't owner
        self.assertIsNone(await b.penalty_registry_title(tg,900,external.id))
        self.assertEqual(await b.penalty_registry_title(tg,901,external.id),"External")
        change.old_chat_member=change.new_chat_member
        change.new_chat_member=NS(status="left",user=actor(520))
        change.date=event+timedelta(seconds=1)
        observed.observe(db,change)
        self.assertFalse(any(row[0]==520 for row in observed.page(db,external.id,"ban")))


if __name__=="__main__":
    unittest.main()
