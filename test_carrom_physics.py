import math
import unittest

import arena_carrom_physics as c


def fictional_shot(board, *pockets):
    return {"balls": {n: p for n, p in board.items() if n not in pockets},
            "potted": [(n, 0) for n in pockets]}


class CarromTests(unittest.TestCase):
    def test_rack_and_offsets(self):
        board = c.rack(7)
        self.assertEqual(len(board),19)
        self.assertEqual(board[19],[320,320])
        self.assertEqual([c.baseline(i, 0) for i in range(4)],
                         [[320,532],[108,320],[320,108],[532,320]])
        self.assertGreaterEqual(min(math.dist(a,b) for i,a in board.items() for j,b in board.items() if i<j), 2*c.COIN_R)
        self.assertFalse(c.valid_placement({3:[320,532]}, 0, 0))
        self.assertTrue(c.valid_placement({3:[320,532]}, 0, c.free_offset({3:[320,532]}, 0)))
        self.assertFalse(c.valid_placement(board, 0, float("nan")))

    def test_real_motion_deterministic_and_no_striker_left(self):
        board = c.rack(4)
        a = c.simulate(board,0,0,-math.pi/2,.92)
        b = c.simulate(board,0,0,-math.pi/2,.92)
        self.assertEqual(a,b)
        self.assertEqual(a["events"][0][1],"strike")
        self.assertTrue(any(t[1]=="hit" for t in a["events"]))
        self.assertNotEqual(a["balls"],board)
        self.assertNotIn(0,a["balls"])
        self.assertEqual(len(board),19)
        self.assertGreater(len(a["frames"]),12)
        self.assertTrue(all(0 <= xy <= c.SIZE for f in a["frames"] for _, x,y in f for xy in (x,y)))

    def test_real_pocket_event_and_striker_scratch(self):
        # From near a lower baseline endpoint toward the corner.
        x, y = c.baseline(0,-1)
        shot = c.simulate({},0,-1,math.atan2(628-y,12-x),.75)
        self.assertEqual(shot["potted"], [(0,3)])
        self.assertTrue(any(t[1:] == ["pocket",0] for t in shot["events"]))

    def test_queen_requires_eligibility_and_next_stroke(self):
        before=c.rack()
        early=c.resolve(before,fictional_shot(before,19),0)
        self.assertIn(19,early["balls"])
        self.assertFalse(early["keep"])
        before.pop(1)
        taken=c.resolve(before,fictional_shot(before,19),0)
        self.assertEqual(taken["queen_pending"],0)
        self.assertTrue(taken["keep"])
        strike=taken["balls"]
        cover=c.resolve(strike,fictional_shot(strike,2),0,queen_pending=0)
        self.assertEqual(cover["queen_owner"],0)
        self.assertIsNone(cover["queen_pending"])
        miss=c.resolve(strike,fictional_shot(strike,10),0,queen_pending=0)
        self.assertIn(19,miss["balls"])
        self.assertIsNone(miss["queen_pending"])
        self.assertFalse(miss["keep"])

    def test_return_never_overlaps_and_does_not_award_uncleared_queen(self):
        board={1:[100.,100.], 9:[320.,320.], 19:[345.,325.],10:[600,600]}
        board.pop(19)
        c.restore_piece(board,19)
        self.assertTrue(all(math.dist(board[19],xy)>=2*c.COIN_R for n,xy in board.items() if n!=19))
        old={1:[100.,100.], 19:[320.,320.],10:[600,600]}
        result=c.resolve(old,fictional_shot(old,1),0)
        self.assertIsNone(result["winner"])
        self.assertTrue(any(c.team_of(n)==0 for n in result["balls"]))

    def test_scratch_due_and_team_color(self):
        board=c.rack()
        scratch=c.resolve(board,fictional_shot(board,0,1),0)
        self.assertEqual(scratch["debts"],(1,0))
        self.assertIn(1,scratch["balls"])
        self.assertTrue(scratch["foul"])
        paid=c.resolve(board,fictional_shot(board,1),0,debts=scratch["debts"])
        self.assertIn(1,paid["balls"])
        self.assertEqual(paid["debts"],(0,0))
        self.assertFalse(paid["keep"])
        other=c.resolve(board,fictional_shot(board,10),0)
        self.assertNotIn(10,other["balls"])
        self.assertFalse(other["keep"])

    def test_winner_points_and_bot_valid_from_every_side(self):
        old={1:[100.,100.],10:[600,600],11:[540,540]}
        won=c.resolve(old,fictional_shot(old,1),0,queen_owner=0)
        self.assertEqual(won["winner"],0)
        self.assertEqual(won["points"],5)
        for side in range(4):
            board=c.rack()
            off,a,p=c.computer_shot(board,side,side%2,seed=1)
            self.assertTrue(c.valid_placement(board,side,off))
            self.assertTrue(c.MIN_POWER<=p<=1)
            self.assertTrue(any(e[1]=="hit" for e in c.simulate(board,side,off,a,p)["events"]))


if __name__=="__main__":
    unittest.main()
