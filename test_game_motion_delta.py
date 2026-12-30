import math, json
import arcade_live as live
import arena_carrom_physics as carrom
import arena_pool_physics as pool

def unpack(motion):
    positions = {}
    result = []
    for delta in motion["frames"]:
        for row in delta:
            if len(row)==1:
                positions.pop(row[0], None)
            else:
                positions[row[0]]=row
        result.append([positions[n] for n in sorted(positions)])
    return result

def test_compact_frame_delta_preserves_positions_and_pockets():
    raw={"frames":[[[0,10,20],[1,30,40]],[[0,12,20],[1,30,40]],[[0,14,20]],[[0,14,20]]],
         "duration":1,"events":[[.5,"pocket",1]]}
    payload={"kind":"carrom","phase":"rolling","motion":raw}
    compact=live.compact_motion_view(payload)["motion"]
    assert compact["encoding"]=="delta1"
    assert compact["frames"][2]==[[0,14,20],[1]]
    assert compact["frames"][3]==[]
    assert unpack(compact)==raw["frames"]
    assert compact["events"] is raw["events"]
    assert "encoding" not in raw
    assert live.compact_motion_view({"phase":"ready"})=={"phase":"ready"}

def test_real_carrom_break_and_pool_motion_smaller_without_loss():
    shots=[carrom.simulate(carrom.rack(seed),0,0,-math.pi/2,.94) for seed in range(4)]
    shots.append(pool.simulate({0:[120,210],1:[470,210],2:[510,210],8:[550,210]},0,.94))
    for shot in shots:
        raw={"duration":shot["duration"],"events":shot["events"],"frames":shot["frames"]}
        compact=live.compact_motion_view({"motion":raw})["motion"]
        assert unpack(compact)==raw["frames"]
        assert len(json.dumps(compact,separators=(',',':')))<len(json.dumps(raw,separators=(',',':')))
