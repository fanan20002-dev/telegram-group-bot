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

    def feed(self,checked=100000):
        with patch.object(cal.official,"fetch_source",return_value=[self.event]),patch.object(cal.time,"time",return_value=checked):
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
        self.feed(113600)
        row = (42,"kfu-event","start",200000,1440)
        self.assertEqual([(u,e["id"],p,t,l) for u,e,p,t,l in cal.candidates(self.path,113600)],[row])
        self.assertTrue(cal.claim(self.path,*row))
        self.assertFalse(cal.claim(self.path,*row))
        self.request(42,120000,"set",eventId="kfu-event",leads=[])
        self.assertFalse(cal.claim(self.path,42,"kfu-event","start",200000,60))

    def test_changed_official_date_replaces_reminder_once(self):
        self.request(42,100000,"set",eventId="kfu-event",leads=[1440])
        self.event["start"]=210000
        self.feed(113600)
        (uid,event,phase,target,lead), = list(cal.candidates(self.path,113600))
        self.assertEqual((phase,target,lead),("start",210000,0))
        self.assertTrue(cal.claim(self.path,uid,event["id"],phase,target,lead))
        cal.finish(self.path,uid,event["id"],phase,target,lead,True)
        self.assertEqual(list(cal.candidates(self.path,113600)),[])
        self.feed(123600)
        self.assertEqual([r[-1] for r in cal.candidates(self.path,123600)],[1440])

    def test_invalid_refresh_preserves_last_verified_snapshot(self):
        with patch.object(cal.official,"fetch_source",return_value=[]):
            cal.refresh(self.path)
        self.assertEqual(self.request(42,100000)["events"],[self.event])
        self.assertEqual(self.request(42,100000)["sources"][0]["checkedAt"],100000)

    def test_end_when_window_already_open(self):
        self.feed(210000)
        result = self.request(42,210000,"set",eventId="kfu-event",leads=[1440])
        self.assertEqual(result["subscriptionsTargets"],{"kfu-event":"end"})


    def test_old_study_start_end_reminder_is_not_sent_or_exposed(self):
        self.event.update(title="بداية الدراسة للفصل الدراسي الأول", startTimed=False)
        self.feed(100000)
        with cal.database(self.path) as db:
            db.execute("INSERT INTO tg_academic_subscription VALUES (?,?,?,?,?)",
                       (42,"kfu-event","end","[60]",300000))
        data=self.request(42,100000)
        self.assertTrue(data["events"][0]["point"])
        self.assertEqual(data["events"][0]["startDate"],data["events"][0]["endDate"])
        self.assertEqual(data["subscriptions"],{})
        self.assertEqual(list(cal.candidates(self.path,100000)),[])

    def test_stale_sources_do_not_generate_reminders(self):
        self.request(42,100000,"set",eventId="kfu-event",leads=[1440])
        self.assertEqual(list(cal.candidates(self.path,113600)),[])


    def test_new_official_edition_badge_once_and_per_program(self):
        self.assertEqual(self.request(None,100000,"news")["news"],[])
        records=[dict(self.event,id=f"new-{i}",edition="1448-2",end=500000)
                 for i in range(3)]
        with patch.object(cal.official,"fetch_source",return_value=records),patch.object(cal.time,"time",return_value=101000):
            cal.refresh(self.path)
        release,=self.request(None,101000,"news")["news"]
        self.assertEqual((release["id"],release["edition"],release["detectedAt"]),("distance","1448-2",101000))
        with patch.object(cal.official,"fetch_source",return_value=records),patch.object(cal.time,"time",return_value=102000):
            cal.refresh(self.path)
        self.assertEqual(self.request(None,102000,"news")["news"],[release])
        self.assertEqual(self.request(None,101000+15*86400,"news")["news"],[])

    def test_no_badge_for_old_or_incomplete_candidate(self):
        wrong=[dict(self.event,edition="1449-1")]
        choices=iter([[self.event],wrong])
        with patch.object(cal.official,"fetch_source",side_effect=lambda *a:next(choices)),patch.object(cal.time,"time",return_value=104000):
            cal.refresh(self.path)
        self.assertEqual(self.request(None,104000,"news")["news"],[])
        self.assertEqual(self.request(None,104000)["events"],[self.event])
