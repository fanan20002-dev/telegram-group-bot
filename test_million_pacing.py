"""The server and visible instructions agree on the 30-second question window."""
import sqlite3
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import arcade_million as million
import student_web
import million_result_voice


class MillionPacingTests(unittest.IsolatedAsyncioTestCase):
    async def test_presenter_finishes_before_shared_question_clock(self):
        room={"cid":-100, "round":1,"id":"test","starter":1,"players":{}}
        arm=Mock()
        with patch.multiple(million, running=lambda s:True, active_players=lambda s:{1:million.wallet.new("لاعب")},
                            draw=lambda *a:(1,NS(prompt="سؤال",answer="أ",wrong=("ب","ج","د"))),
                            arm=arm,db=lambda:Mock()), patch.object(million.arena_quiz_voice,"load",return_value=("zw==",3)), patch.object(million.arena_quiz_voice,"stake_recordings",return_value={}):
            await million.show(room)
            self.assertEqual(room["phase"],"reading")
            self.assertNotIn("prompt",million.view(room,2))
            spoken=await million.play(room,NS(id=2),"quiz_prompt_audio",room["stamp"])
            self.assertEqual(spoken["audio"],"zw==")
            self.assertGreater(spoken["startsIn"],0)
            stale=await million.play(room,NS(id=2),"quiz_prompt_audio","old-stamp")
            self.assertIsNone(stale["audio"])
            await million.play(room,NS(id=2),"0",room["stamp"])
            self.assertEqual(room["audience"],{})
            arm.assert_called_once_with(room,million.READ_LEAD+3+.25,million.open_question)
            await million.open_question(room)
            self.assertNotIn("reading_audio",room)
            self.assertEqual(room["phase"],"open")
            self.assertEqual(million.view(room,1)["prompt"],"سؤال")
            self.assertAlmostEqual(room["deadline"]-million.time.monotonic(),30,delta=.2)
            self.assertAlmostEqual(million.view(room,1)["left"],million.view(room,2)["left"],delta=.03)
            arm.assert_called_with(room,30,million.resolve)
        self.assertIn("30 ثانية",million.RULES)
        self.assertIn("٢٥ سؤالًا",million.RULES)
        self.assertNotIn("15 ثانية",million.RULES)

    async def test_unavailable_speaker_still_opens_with_full_time(self):
        room={"cid":-100,"round":1,"id":"test","players":{}}
        arm=Mock()
        with patch.multiple(million,running=lambda s:True,active_players=lambda s:{1:million.wallet.new("لاعب")},
                            draw=lambda *a:(1,NS(prompt="سؤال",answer="أ",wrong=("ب","ج","د"))),
                            arm=arm,db=lambda:Mock()),patch.object(million.arena_quiz_voice,"load",return_value=None):
            await million.show(room)
        self.assertEqual(room["phase"],"open")
        arm.assert_called_once_with(room,30,million.resolve)

    async def test_player_amount_is_spoken_before_shared_question(self):
        first=million.wallet.new("أحمد")
        second=million.wallet.new("خالد")
        second["solved"]=2
        room={"cid":-100,"round":3,"id":"test","starter":1,"players":{1:first,2:second}}
        arm=Mock()
        with patch.multiple(million,running=lambda s:True,
                            draw=lambda *a:(1,NS(prompt="سؤال",answer="أ",wrong=("ب","ج","د"))),
                            arm=arm,db=lambda:Mock()), patch.object(million.arena_quiz_voice,"load",return_value=("zw==",3)), patch.object(million.arena_quiz_voice,"stake_recordings",return_value={0:("AA==",2),25000:("AQ==",2.4)}):
            await million.show(room)
            a=await million.play(room,NS(id=1),"quiz_prompt_audio",room["stamp"])
            b=await million.play(room,NS(id=2),"quiz_prompt_audio",room["stamp"])
            viewer=await million.play(room,NS(id=3),"quiz_prompt_audio",room["stamp"])
            self.assertEqual(a["stakeAudio"],"AA==")
            self.assertEqual(b["stakeAudio"],"AQ==")
            self.assertNotIn("stakeAudio",viewer)
            self.assertAlmostEqual(b["startsIn"]-b["stakeStartsIn"],2.62,places=2)
            self.assertEqual(million.view(room,1)["questionValue"],0)
            self.assertEqual(million.view(room,2)["questionValue"],25000)
            await million.open_question(room)
            preview1=million.view(room,1)
            preview2=million.view(room,2)
            self.assertEqual(preview1["phase"],"preview")
            self.assertEqual((preview1["prompt"],preview1["options"]),(preview2["prompt"],preview2["options"]))
            self.assertEqual(len(preview2["options"]),4)
            self.assertEqual(preview2["questionValue"],25000)
            await million.play(room,NS(id=1),"quiz_ready",room["stamp"])
            await million.play(room,NS(id=3),"quiz_ready",room["stamp"])
            arm.assert_called_with(room,million.READY_GRACE,million.activate_question)
            await million.play(room,NS(id=2),"quiz_ready",room["stamp"])
            arm.assert_called_with(room,.8,million.activate_question)
            self.assertFalse(million.view(room,1)["needsReady"])
            self.assertFalse(million.view(room,2)["needsReady"])
            await million.activate_question(room)
            self.assertAlmostEqual(million.view(room,2)["left"],30,delta=.15)
            arm.assert_called_with(room,30,million.resolve)

    async def test_late_second_device_still_gets_full_recording_before_countdown(self):
        now=million.time.monotonic()
        room={"phase":"reading","stamp":"r","players":{1:million.wallet.new("أول"),2:million.wallet.new("ثاني")},
              "reading_audio":"AA==","read_start":now-.5,"read_duration":3,"deadline":now+2.75}
        with patch.object(million,"running",return_value=True), patch.object(million,"arm") as arm:
            audio=await million.play(room,NS(id=2),"quiz_prompt_audio","r")
            self.assertEqual(audio["audio"],"AA==")
            self.assertAlmostEqual(audio["startsIn"],.4,delta=.1)
            self.assertGreater(room["deadline"],now+3.4)
            self.assertEqual(room["phase"],"reading")
            arm.assert_called_once()

    async def test_personal_result_is_only_available_to_the_scored_player(self):
        room={"stamp":"r","phase":"between","answer_results":{1:(True,25000),3:(False,-25000)},
              "players":{1:{"name":"خالد"},3:{"name":"أحمد"}}}
        with patch.object(million_result_voice,"audio",return_value=None):
            won=await million.play(room,NS(id=1),"quiz_result_audio","r")
            self.assertEqual(won["speech"],"ممتاز يا خالد. ربحت خمسة وعشرين ألف ريال.")
            lost=await million.play(room,NS(id=3),"quiz_result_audio","r")
            self.assertEqual(lost["speech"],"للأسف يا أحمد. خسرت خمسة وعشرين ألف ريال.")
            self.assertIsNone((await million.play(room,NS(id=2),"quiz_result_audio","r"))["audio"])
            self.assertIsNone((await million.play(room,NS(id=1),"quiz_result_audio","stale"))["audio"])

    def test_reveal_window_covers_five_second_applause(self):
        room={}
        with patch.object(million,"arm") as arm:
            million.schedule_next(room)
        self.assertEqual(room["phase"],"between")
        self.assertGreaterEqual(million.REVEAL_SECONDS,12)
        arm.assert_called_once_with(room,million.REVEAL_SECONDS,million.advance)

    def test_topic_rotation_depletion_and_per_group_history(self):
        conn=sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.executescript("""
          CREATE TABLE tg_million_decks(chat_id INTEGER,level INTEGER,remaining TEXT,cycle INTEGER,PRIMARY KEY(chat_id,level));
          CREATE TABLE tg_million_deck_recent(chat_id INTEGER,level INTEGER,seen TEXT,PRIMARY KEY(chat_id,level));
        """)
        with patch.object(million,"db",return_value=conn):
            for level,pool in enumerate(million.LOOKUP):
                recent=[];keys=[]
                for _ in pool:
                    key,item=million.draw(-101,level,recent)
                    self.assertNotIn(key,keys)
                    topic=million.TOPICS[item.prompt]
                    if len(keys)<6:
                        self.assertNotIn(topic,recent)
                    keys.append(key);recent=(recent+[topic])[-2:]
                new,_=million.draw(-101,level,recent)
                self.assertNotIn(new,keys[-3:])
            self.assertIsNone(conn.execute("SELECT cycle FROM tg_million_decks WHERE chat_id=-102").fetchone())
            million.draw(-102,0)
            self.assertEqual(conn.execute("SELECT cycle FROM tg_million_decks WHERE chat_id=-102 AND level=0").fetchone(),(1,))

    def test_original_score_is_shipped_and_cacheable(self):
        handler=NS(path="/arena/quiz-score-v2.mp3",send_response=Mock(),send_header=Mock(),end_headers=Mock(),wfile=NS(write=Mock()))
        self.assertTrue(student_web.handle_get(handler,handler.path))
        handler.send_response.assert_called_once_with(200)
        headers=dict(c.args for c in handler.send_header.call_args_list)
        self.assertEqual(headers["Content-Type"],"audio/mpeg")
        self.assertIn("immutable",headers["Cache-Control"])
        self.assertLess(int(headers["Content-Length"]),150000)
        artwork=NS(path="/arena/quiz-hero-v1.svg",send_response=Mock(),send_header=Mock(),end_headers=Mock(),wfile=NS(write=Mock()))
        self.assertTrue(student_web.handle_get(artwork,artwork.path))
        self.assertEqual(dict(c.args for c in artwork.send_header.call_args_list)["Content-Type"],"image/svg+xml")

    def test_celebration_only_when_a_real_virtual_prize_was_won(self):
        room=dict(starter=1,players={1:dict(status="winner", solved=15,points=19,earned=1000000,provisional=0)},
                  phase="finished",ended="اكتملت",id="test",stamp="last",round=15)
        self.assertTrue(million.view(room,1)["hasWinner"])
        self.assertTrue(million.view(room,2)["hasWinner"])
        room["players"][1]["status"]="eliminated"
        self.assertFalse(million.view(room,2)["hasWinner"])
