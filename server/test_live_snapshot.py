import copy
import asyncio
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import main
import import_snapshot
from import_snapshot import prepare, publish
from live_db import get_conn


def record(bid, avatar="h", camp="hunter", outcome="win", hero=1, **changes):
    return {"battle_id": bid, "avatar_id": avatar, "camp": camp, "hero_id": hero,
            "hero_name": camp + str(hero), "outcome": outcome, "source": "official_battle_history_response",
            "battle_has_ai": False, "is_ai": 0, "ai_player_count": 0,
            "unknown_ai_player_count": 0, "players_returned": 10,
            "match_type": 1347, "original_match_type": 1347, "role_audit_status": "fields_agree",
            "battle_time_cst": "2026-11-01T10:00:00+08:00", **changes}


def fixture():
    return {"normalization_checks": [], "finished_at": 1793611897, "top_each": 2,
            "rows": [{"avatar_id": "h", "camp": "hunter", "sample": {}},
                     {"avatar_id": "s", "camp": "survivor", "sample": {}},
                     {"avatar_id": "hidden", "camp": "hunter", "sample": None}],
            "player_battles": [record("win"), record("tie", outcome="tie"), record("loss", outcome="loss"),
                               record("win", "s", "survivor", "loss")]}


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "source.json"
        self.db = self.root / "live.db"

    def tearDown(self):
        self.temp.cleanup()

    def publish(self, data=None):
        self.source.write_text(json.dumps(data or fixture()), encoding="utf-8")
        return publish(self.source, self.db)

    def test_filters_board_camp_ai_unknown_modes_and_incomplete_matches(self):
        data = fixture()
        data["player_battles"] += [record("other", camp="survivor"), record("outsider", avatar="outside"),
            record("ai", battle_has_ai=True), record("unknown", unknown_ai_player_count=1),
            record("mode", original_match_type=1349), record("incomplete", players_returned=9),
            record("selfai", is_ai=1)]
        self.assertEqual(len(prepare(data)[2]), 4)

    def all_match(self, bid='full'):
        return [record(bid, avatar='s%s'%i, camp='survivor', outcome='win', hero=5 if i<2 else 6) for i in range(8)] + [record(bid, avatar='h%s'%i, outcome='loss', hero=7) for i in range(2)]

    def test_all_players_include_outsiders_and_same_role_twice_per_match(self):
        data = {**fixture(), 'stat_scope':'all_participants', 'participant_battles':self.all_match()}
        self.publish(data)
        with patch.object(main,'get_conn',lambda:get_conn(self.db)):
            s=main.summary()
            self.assertEqual((s['total_picks'],s['total_battles'],s['total_players']),(10,1,10))
            self.assertEqual(s['side_samples'],{'hunter':2,'survivor':8})
            miner=main.role_detail(5,'survivor')['stats']
            self.assertEqual((miner['picks'],miner['pick_rate']),(2,25))
            self.assertEqual(main.role_detail(7,'hunter')['stats']['picks'],2)

    def test_repeated_match_copies_deduplicate_by_player_not_role(self):
        people=self.all_match()
        data={**fixture(),'stat_scope':'all_participants','participant_battles':people+copy.deepcopy(people)}
        self.assertEqual(len(prepare(data)[2]),10)
        data['participant_battles']+=self.all_match('another')
        self.assertEqual(len(prepare(data)[2]),20)

    def test_all_players_reject_partial_lineups(self):
        data={**fixture(),'stat_scope':'all_participants','participant_battles':self.all_match()[:-1]}
        with self.assertRaises(ValueError):prepare(data)

    def test_reimport_is_idempotent_and_keeps_file_unchanged(self):
        self.assertTrue(self.publish()["changed"])
        old = self.db.read_bytes()
        self.assertFalse(publish(self.source, self.db)["changed"])
        self.assertEqual(old, self.db.read_bytes())

    def test_failed_import_preserves_previous_snapshot(self):
        self.publish()
        old = self.db.read_bytes()
        for change in [{"outcome": None}, {"role_audit_status": "missing"}, {"battle_id": "mock_b"}]:
            data = fixture()
            data["player_battles"][0].update(change)
            with self.assertRaises(ValueError):
                self.publish(data)
            self.assertEqual(old, self.db.read_bytes())

    def test_empty_filtered_snapshot_does_not_replace_previous(self):
        self.publish()
        old = self.db.read_bytes()
        data = fixture()
        data["player_battles"] = []
        with self.assertRaises(ValueError):
            self.publish(data)
        self.assertEqual(old, self.db.read_bytes())

    def test_identical_duplicates_deduplicate_and_conflicts_fail(self):
        data = fixture()
        data["player_battles"].append(copy.deepcopy(data["player_battles"][0]))
        self.assertEqual(len(prepare(data)[2]), 4)
        data["player_battles"][-1]["outcome"] = "tie"
        with self.assertRaises(ValueError):
            prepare(data)

    def test_next_snapshot_backs_up_previous_and_legacy(self):
        legacy = self.root / "app.db"
        with closing(sqlite3.connect(legacy)) as conn:
            conn.execute("CREATE TABLE sentinel(value)")
            conn.execute("INSERT INTO sentinel VALUES(42)")
            conn.commit()
        self.publish()
        data = fixture()
        data["finished_at"] += 1
        self.publish(data)
        backups = list((self.root / "backups").glob("*.db"))
        self.assertEqual(len(backups), 2)
        with closing(sqlite3.connect(legacy)) as conn:
            self.assertEqual(conn.execute("SELECT * FROM sentinel").fetchone(), (42,))

    def test_api_ties_distinct_camps_and_zero_samples(self):
        data = fixture()
        data["player_battles"].append(record("excluded", hero=2, battle_has_ai=True))
        self.publish(data)
        with patch.object(main, "get_conn", lambda: get_conn(self.db)):
            summary = main.summary()
            self.assertEqual((summary["total_picks"], summary["total_battles"], summary["total_players"]), (4, 3, 2))
            self.assertEqual((summary["leaderboard_players"], summary["public_players"], summary["unavailable_players"]), (3, 2, 1))
            hunter = main.role_detail(1, "hunter")
            self.assertEqual((hunter["stats"]["wins"], hunter["stats"]["ties"], hunter["stats"]["win_rate"]), (1, 1, 66.67))
            self.assertEqual(hunter["trend"][0]["win_rate"], 66.67)
            self.assertEqual(main.role_detail(1, "survivor")["stats"]["win_rate"], 0)
            zero = main.role_detail(2, "hunter")
            self.assertIsNone(zero["stats"]["win_rate"])
            self.assertEqual(zero["trend"], [])
            self.assertEqual(zero["tiers"], [])
            with self.assertRaises(main.HTTPException) as error:
                main.role_detail(1)
            self.assertEqual(error.exception.status_code, 400)
            self.assertNotIn("db", main.health())

    def test_missing_database_is_not_automatically_created(self):
        with self.assertRaises(sqlite3.Error):
            with get_conn(self.db):
                pass
        self.assertFalse(self.db.exists())

    def test_rate_rounding_matches_excel_at_half_cent_boundary(self):
        data = fixture()
        data['player_battles'] = [record('b%s' % i, outcome='win' if i < 21 else 'loss') for i in range(32)]
        self.publish(data)
        with patch.object(main, 'get_conn', lambda: get_conn(self.db)):
            detail = main.role_detail(1, 'hunter')
            self.assertEqual(detail['stats']['win_rate'], 65.63)
            self.assertEqual(detail['trend'][0]['win_rate'], 65.63)

    def test_default_import_follows_latest_successful_source_inside_capture(self):
        capture = self.root / 'capture/analysis'
        capture.mkdir(parents=True)
        manifest = capture / 'latest_snapshot.json'
        with patch.object(import_snapshot, 'ROOT', self.root), patch.object(import_snapshot, 'SOURCE_MANIFEST', manifest):
            self.assertEqual(import_snapshot.default_source().parent, capture)
            manifest.write_text(json.dumps({'source':'capture/analysis/daily/source.json'}),encoding='utf-8')
            self.assertEqual(import_snapshot.default_source(),capture / 'daily/source.json')
            manifest.write_text(json.dumps({'source':'../outside.json'}),encoding='utf-8')
            with self.assertRaises(ValueError):
                import_snapshot.default_source()

    def test_http_missing_snapshot_returns_503_without_mock_fallback(self):
        async def request():
            messages = []
            sent = False
            async def receive():
                nonlocal sent
                if not sent:
                    sent = True
                    return {"type": "http.request", "body": b"", "more_body": False}
                await asyncio.Event().wait()
            async def send(message):
                messages.append(message)
            scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
                     "method": "GET", "path": "/api/health", "raw_path": b"/api/health",
                     "query_string": b"", "headers": [], "scheme": "http", "http_version": "1.1"}
            await main.app(scope, receive, send)
            return messages
        with patch.object(main, "get_conn", lambda: get_conn(self.db)):
            messages = asyncio.run(request())
        self.assertEqual(next(m for m in messages if m["type"] == "http.response.start")["status"], 503)
        self.assertFalse(self.db.exists())


if __name__ == "__main__":
    unittest.main()
