"""Verify the on-device generated Arabic readings cover the complete live bank."""
import base64
from pathlib import Path
import unittest

import arena_quiz_voice as narration
from arcade_million_bank import CAPITALS, GENERAL_LOOKUP


class RecordedQuizTests(unittest.TestCase):
    def test_every_eligible_question_has_arabic_recording(self):
        keys={key for level in GENERAL_LOOKUP for key in level}
        self.assertGreater(len(keys),680)
        self.assertEqual(set(narration.manifest()),keys)
        for key in keys:
            encoded,duration=narration.load(key)
            data=base64.b64decode(encoded,validate=True)
            self.assertGreater(duration,.4)
            self.assertGreater(len(data),700)
            self.assertTrue(data.startswith(b"ID3") or (data[0]==0xff and data[1]&0xe0==0xe0))
        self.assertIsNone(narration.load("../wrong.mp3"))

    def test_reviewed_capital_spellings_have_single_distinct_answer(self):
        expected={"ما عاصمة المغرب؟":"الرباط","ما عاصمة عُمان؟":"مسقط",
                  "ما عاصمة المكسيك؟":"مدينة مكسيكو","ما عاصمة بوتسوانا؟":"غابوروني"}
        named=dict(CAPITALS)
        self.assertEqual(named["مدغشقر"],"أنتاناناريفو")
        self.assertEqual(named["أرمينيا"],"يريفان")
        self.assertEqual(named["البرتغال"],"لشبونة")
        found={}
        for level in GENERAL_LOOKUP:
            for item in level.values():
                if item.prompt in expected:
                    found[item.prompt]=item.answer
                    self.assertEqual(len(set((item.answer,*item.wrong))),4)
        self.assertEqual(found,expected)

    def test_no_runtime_model_or_espeak_fallback_is_needed(self):
        source=(Path(__file__).parent/"arcade_million.py").read_text()
        self.assertIn("arena_quiz_voice.load",source)
        self.assertNotIn("arena_finish.quiz_prompt",source)
