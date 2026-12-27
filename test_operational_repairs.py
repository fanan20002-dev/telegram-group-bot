from datetime import datetime
import sqlite3
from pathlib import Path
from contextlib import closing

import backup_security
import runtime_memory
import weekly_ad_schedule as ads


def moment(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=ads.ZONE)


def test_announcement_keeps_approved_slots_and_skips_old_exception():
    done = set()
    thursday = moment(2026, 12, 31, 21)
    sunday = moment(2027, 1, 3, 21)
    assert ads.next_slot(moment(2026, 12, 27, 20), done.__contains__) == thursday
    assert ads.next_slot(moment(2026, 12, 31, 20), done.__contains__) == thursday
    assert ads.next_slot(moment(2026, 12, 31, 21, 8), done.__contains__) == thursday
    assert ads.next_slot(moment(2026, 12, 31, 21, 30), done.__contains__) == sunday
    done.add("2026-12-31")
    assert ads.next_slot(moment(2026, 12, 31, 21, 8), done.__contains__) == sunday
    assert ads.next_slot(moment(2027, 1, 3, 21, 8), done.__contains__) == sunday
    assert ads.next_slot(moment(2027, 1, 3, 21, 30), done.__contains__) == moment(2027, 1, 10, 21)


def test_snapshots_are_restorable_with_separate_rotation(tmp_path):
    path = tmp_path / "current.db"
    with closing(sqlite3.connect(path)) as source:
        source.execute("PRAGMA journal_mode=WAL")
        source.execute("CREATE TABLE checks (value)")
        for n in range(4):
            source.execute("INSERT INTO checks VALUES(?)", (n,))
            source.commit()
            backup_security.keep_local_snapshot(path, kind="prestart")
        backup_security.keep_local_snapshot(path)
        folder = path.parent / ".bot_backups"
        startup = sorted(folder.glob("bot_prestart_*.db"))
        manual = list(folder.glob("bot_manual_*.db"))
        assert len(startup) == 3 and len(manual) == 1
        for candidate in (startup[-1], manual[0]):
            assert candidate.stat().st_mode & 0o777 == 0o600
            with closing(sqlite3.connect(candidate)) as restored:
                assert restored.execute("PRAGMA integrity_check").fetchone() == ("ok",)
                assert restored.execute("SELECT value FROM checks ORDER BY value").fetchall() == [(0,), (1,), (2,), (3,)]


def test_memory_v2_v1_and_unlimited(tmp_path):
    (tmp_path / "memory.current").write_text("420")
    (tmp_path / "memory.max").write_text("512")
    assert runtime_memory.read_usage(tmp_path) == (420, 512)
    (tmp_path / "memory.max").write_text("max")
    assert runtime_memory.read_usage(tmp_path) is None
    group = tmp_path / "memory"
    group.mkdir()
    (group / "memory.usage_in_bytes").write_text("400")
    (group / "memory.limit_in_bytes").write_text("512")
    assert runtime_memory.read_usage(tmp_path) == (400, 512)


def test_production_game_gate_without_telegram():
    import ast
    import arcade_admin_access
    tree = ast.parse(Path(__file__).with_name("bot.py").read_text())
    names = {"game_group_row", "game_group_state", "game_enabled", "game_set_state"}
    functions = ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef)
                                and n.name in names], type_ignores=[])
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE external_group_control(chat_id PRIMARY KEY, is_external,
                added_by, title, enabled, is_member);
            INSERT INTO external_group_control VALUES(-1,0,100,'one',1,1),(-2,1,200,'two',1,1);
            CREATE TABLE tg_arcade_v2_group_settings(chat_id PRIMARY KEY, enabled,
                owner_blocked, updated_by, updated_at);
        """)
        arcade_admin_access.install(db)
        context = dict(db=db, arcade_admin_access=arcade_admin_access, now=lambda: "",
                       chat_text_lock_enabled=lambda _: False, GAME_SESSIONS={}, log_action=lambda *_: None)
        exec(compile(functions, "bot-game-gates", "exec"), context)
        enabled, set_state = context["game_enabled"], context["game_set_state"]
        assert not enabled(-1) and not enabled(-2)
        arcade_admin_access.observe(db, -2, "administrator")
        assert not enabled(-1) and enabled(-2)
        set_state(-2, 200, enabled=False)
        arcade_admin_access.observe(db, -2, "administrator")
        assert not enabled(-2)
        set_state(-2, 200, enabled=True)
        arcade_admin_access.observe(db, -2, "member")
        assert not enabled(-2)
