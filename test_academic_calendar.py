from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import academic_calendar as cal
import student_web


class AcademicCalendarTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=str(Path(self.tmp.name)/"calendar.sqlite")
        self.src=patch.object(cal.official,"SOURCES",{"distance":"https://www.kfu.edu.sa/"})
        self.src.start()
        self.addCleanup(self.src.stop)
        self.event={"id":"kfu-event","title":"التسجيل","source":"distance",
                    "url":"https://www.kfu.edu.sa/","start":200000,
                    "end":300000,"startDate":"1970-01-03","endDate":"1970-01-04",
                    "startTimed":True,"endTimed":True}
        with cal.database(self.path) as db:
            cal.install(db)
            db.execute("DELETE FROM tg_academic_source")
        self.feed()

    def feed(self):
        with patch.object(cal.official,"fetch_source",return_value=[self.event]),patch.object(cal.time,"time",return_value=100000):
            cal.refresh(self.path)

    def request(self,uid,now,action="list",**data):
        with cal.database(self.path) as db:
            return cal.state(db,uid,now,{"action":action,**data})

    def test_public_lookup_private_mutation(self):
        self.assertEqual(self.request(None,100000)["events"],[self.event])
        with self.assertRaises(student_web.Problem) as cm:
            self.request(None,100000,"set",eventId="kfu-event",leads=[60])
        self.assertEqual(cm.exception.status,401)
        self.assertEqual(self.request(42,100000,"set",eventId="kfu-event",leads=[60])["subscriptions"],{"kfu-event":[60]})
        self.assertEqual(self.request(41,100000)["subscriptions"],{})
        self.assertEqual(self.request(42,100000,"set",eventId="kfu-event",leads=[])["subscriptions"],{})

    def test_delivery_restart_dedup_and_unsubscribe_race(self):
        self.request(42,100000,"set",eventId="kfu-event",leads=[60,1440])
        row = (42,"kfu-event","start",200000,1440)
        self.assertEqual([(u,e["id"],p,t,l) for u,e,p,t,l in cal.candidates(self.path,113600)],[row])
        self.assertTrue(cal.claim(self.path,*row))
        self.assertFalse(cal.claim(self.path,*row))
        self.request(42,120000,"set",eventId="kfu-event",leads=[])
        self.assertFalse(cal.claim(self.path,42,"kfu-event","start",200000,60))

    def test_changed_official_date_replaces_reminder_once(self):
        self.request(42,100000,"set",eventId="kfu-event",leads=[1440])
        self.event["start"]=210000
        self.feed()
        (uid,event,phase,target,lead), = list(cal.candidates(self.path,113600))
        self.assertEqual((phase,target,lead),("start",210000,0))
        self.assertTrue(cal.claim(self.path,uid,event["id"],phase,target,lead))
        cal.finish(self.path,uid,event["id"],phase,target,lead,True)
        self.assertEqual(list(cal.candidates(self.path,113600)),[])
        self.assertEqual([r[-1] for r in cal.candidates(self.path,123600)],[1440])

    def test_invalid_refresh_preserves_last_verified_snapshot(self):
        with patch.object(cal.official,"fetch_source",return_value=[]):
            cal.refresh(self.path)
        self.assertEqual(self.request(42,100000)["events"],[self.event])
        self.assertEqual(self.request(42,100000)["sources"][0]["checkedAt"],100000)

    def test_end_when_window_already_open(self):
        result = self.request(42,210000,"set",eventId="kfu-event",leads=[1440])
        self.assertEqual(result["subscriptionsTargets"],{"kfu-event":"end"})
