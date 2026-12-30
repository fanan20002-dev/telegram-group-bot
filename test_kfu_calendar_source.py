from datetime import date
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import kfu_calendar_source as src


TITLE = "بداية فترة تسجيل المقررات"


def distance(*, start="2027/01/10", end="2027/01/12", note=True):
    def digits(value):
        return value.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    data = {"groups": [
        {"dateLabel": f"الأحد {digits(start)} - ١٤٤٨/٠٨/٠٢", "events": [
            {"desc": TITLE, "start": digits(start), "end": end},
        ]},
        {"dateLabel": "الثلاثاء 2027/01/12 - 1448/08/04", "events": [
            {"desc": "موعد آخر", "end": "2027/01/12"},
        ]},
    ]}
    prefix = "<p>تبدأ فترات التسجيل للمقررات الساعة السادسة مساء وتنتهي السادسة مساء من التواريخ المعلنة أعلاه.</p>" if note else ""
    return prefix + '<script type="application/json" id="events-data-term1">' + json.dumps(data) + '</script>' + '''
    <!-- <script type="application/json" id="events-data-term2">old unpublished content</script> -->
    '''


class CalendarTests(unittest.TestCase):
    def test_distance_dates_and_exclusive_end(self):
        events = src.parse_events(distance())
        self.assertEqual(len(events), 2)
        registration, day_only = events
        self.assertEqual(registration["start"], src.stamped(date(2027,1,10),18))
        self.assertEqual(registration["end"], src.stamped(date(2027,1,12),18))
        self.assertTrue(registration["startTimed"])
        self.assertEqual(registration["endHijri"], "1448/08/04")
        self.assertEqual(day_only["startDate"], "2027-01-12")
        self.assertEqual(day_only["endDate"], "2027-01-12")
        self.assertEqual(day_only["end"], src.stamped(date(2027,1,13)))
        self.assertFalse(day_only["endTimed"])

    def test_study_start_with_hidden_span_is_single_day(self):
        fixture = distance(start="2027/01/10", end="2027/01/12").replace(
            json.dumps(TITLE), json.dumps("بداية الدراسة للفصل الدراسي الأول"))
        point=src.parse_events(fixture)[0]
        self.assertTrue(point["point"])
        self.assertEqual(point["startDate"],"2027-01-10")
        self.assertEqual(point["endDate"],"2027-01-10")
        self.assertEqual(point["end"],src.stamped(date(2027,1,11)))

    def test_times_not_inferred_without_official_note(self):
        reg = src.parse_events(distance(note=False))[0]
        self.assertFalse(reg["startTimed"])
        self.assertFalse(reg["endTimed"])

    def test_stable_id_after_date_edit(self):
        base = src.parse_events(distance())[0]
        moved = src.parse_events(distance(start="2027/01/11"))[0]
        self.assertEqual(base["id"], moved["id"])
        self.assertNotEqual(base["start"], moved["start"])

    def test_impossible_range_uses_exact_published_deadline_only(self):
        activity = "طلب تأجيل الدراسة للفصل الدراسي الثاني من العام الجامعي 1448 هـ"
        groups = [
            {"dateLabel":"الأحد 2027/01/03 - 1448/07/25", "events":[
                {"desc":"بداية تقديم "+activity, "start":"2027/01/03","end":"2026/01/14"}]},
            {"dateLabel":"الخميس 2027/01/14 - 1448/08/06", "events":[
                {"desc":"آخر موعد لتقديم "+activity, "start":"2027/01/14","end":"2027/01/14"}]},
        ]
        def document():
            return '<script type="application/json" id="events-data-term2">'+json.dumps({"groups":groups})+'</script>'
        begin, close = src.parse_events(document())
        self.assertEqual(begin["endDate"], "2027-01-14")
        self.assertEqual(begin["endHijri"],"1448/08/06")
        self.assertEqual(close["startDate"],begin["endDate"])
        groups[1]["events"][0]["desc"] += " آخر"
        with self.assertRaises(ValueError):
            src.parse_events(document())

    def test_general_literal_ignores_comments_not_strings(self):
        data = '''/* const calendarData = ["bad"]; */
        const calendarData = [
          // unpublished
          { appoint: "اختبار // جماعي", from: "2027/01/10", to: "2027/01/10",
            fromH: "1448/08/02", toH: "1448/08/02", },
        ];'''
        item, = src.parse_events(data, "general")
        self.assertEqual(item["title"], "اختبار // جماعي")
        self.assertEqual(item["url"], src.GENERAL_URL)
        with self.assertRaises(ValueError):
            src.parse_events(data + " runOtherCode();", "general")

    def test_malformed_or_missing_data_refused(self):
        for doc in ("<html>no source</html>", distance(end="2026/02/27"), distance(end="2027/02/30")):
            with self.subTest(doc=doc):
                with self.assertRaises(ValueError):
                    src.parse_events(doc)

    def test_https_official_exact_host(self):
        self.assertTrue(src.authorized_url(src.GENERAL_DATA))
        self.assertFalse(src.authorized_url("https://www.kfu.edu.sa.evil.example/a"))
        self.assertFalse(src.authorized_url("http://www.kfu.edu.sa/a"))

    def test_fetch_selects_official_distance_endpoint(self):
        with patch.object(src, "download", return_value=distance()) as request:
            self.assertEqual(len(src.fetch_source("distance")), 2)
            request.assert_called_once_with(src.DISTANCE_URL)


if __name__ == "__main__":
    unittest.main()
