import json
import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

import voice_process


FAKE = """
import json, os, select, sys, time
assert 'BOT_TOKEN' not in os.environ
while select.select([sys.stdin.buffer], [], [], .3)[0]:
    raw = sys.stdin.buffer.readline()
    if not raw:
        break
    engine, text = json.loads(raw)
    if text == 'sleep':
        time.sleep(10)
    elif text == 'break':
        os._exit(42)
    result = None if text is None else ['test-wav', 2.0] if engine == 'bank' else 'test-result'
    print(json.dumps([True, result]), flush=True)
"""


class VoiceProcessTests(unittest.TestCase):
    def setUp(self):
        self.worker = voice_process.VoiceWorker(argv=(sys.executable, "-c", FAKE))
        self.addCleanup(self.worker.close)

    def test_bounded_local_process_exits_idle_and_restarts_only_on_demand(self):
        with patch.dict(os.environ, {"BOT_TOKEN": "fixture-not-sent-to-child"}):
            self.assertIsNone(self.worker.process)
            self.assertFalse(self.worker.ready("bank"))
            self.assertEqual(self.worker.clip("bank", "سؤال"), ("test-wav", 2.0))
            first = self.worker.process
            self.assertEqual(self.worker.clip("million", "نتيجة"), "test-result")
            self.assertIs(self.worker.process, first)
            first.wait(timeout=3)
            self.assertFalse(self.worker.ready("bank"))
            self.assertEqual(self.worker.clip("bank", "مرة ثانية"), ("test-wav", 2.0))
            self.assertIsNot(first, self.worker.process)

    def test_invalid_request_never_starts_process(self):
        for value in (None, "", "ا", "أ" * 331, {}):
            self.assertIsNone(self.worker.clip("bank", value))
        self.assertIsNone(self.worker.clip("other","تحقق"))
        self.assertIsNone(self.worker.process)

    def test_warm_is_on_demand_and_clears_readiness_when_child_exits(self):
        self.worker.warm("bank")
        end = time.monotonic() + 2
        while not self.worker.ready("bank") and time.monotonic()<end:
            time.sleep(.015)
        self.assertTrue(self.worker.ready("bank"))
        self.worker.process.wait(timeout=3)
        self.assertFalse(self.worker.ready("bank"))

    def test_dead_child_cannot_leave_stale_readiness(self):
        self.assertIsNone(self.worker.clip("bank", "break"))
        self.assertFalse(self.worker.ready("bank"))
        self.assertIsNone(self.worker.process)


if __name__ == "__main__":
    unittest.main()
