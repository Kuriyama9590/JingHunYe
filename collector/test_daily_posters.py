import copy
import hashlib
import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

import build_daily_posters

from build_daily_posters import (ART_DIR, CST, FONT_DIR, SAFE_BOX, SIZE, Canvas, load_art,
                                percentage, render, render_cover, render_methodology, summarize)


def fixture():
    people = []
    for index in range(10):
        survivor = index < 8
        people.append({
            "battle_id": "one", "avatar_id": f"p{index}",
            "camp": "survivor" if survivor else "hunter",
            "hero_id": 5 if index < 2 else 6,
            "hero_name": "矿工" if index < 2 else "角色6",
            "outcome": "win" if survivor else "loss",
            "source": "official_battle_history_response", "battle_has_ai": False,
            "is_ai": 0, "ai_player_count": 0, "unknown_ai_player_count": 0,
            "players_returned": 10, "match_type": 1347, "original_match_type": 1347,
            "role_audit_status": "fields_agree", "battle_time_cst": "2026-11-01T10:00:00+08:00",
        })
    return {
        "run_id": "20261107_113828", "stat_scope": "all_participants", "top_each": 1,
        "normalization_checks": [],
        "started_at": datetime(2026, 11, 7, 11, tzinfo=CST).timestamp(),
        "finished_at": datetime(2026, 11, 7, 12, tzinfo=CST).timestamp(),
        "rows": [{"avatar_id": "p8", "camp": "hunter", "rank": 1, "sample": {}},
                 {"avatar_id": "p0", "camp": "survivor", "rank": 1, "sample": {}}],
        "participant_battles": people, "player_battles": [],
    }


class DailyPosterTests(unittest.TestCase):
    def test_verified_publication_source_is_reusable_without_changing_app_database(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            source = root / 'capture/analysis/day/source.json'
            source.parent.mkdir(parents=True)
            source.write_bytes(b'checked source')
            manifest = root / 'outputs/daily_images/latest_publication.json'
            manifest.parent.mkdir(parents=True)
            entry = {'snapshot_date': '2026-11-09', 'source': source.relative_to(root).as_posix(),
                     'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
                     'independently_verified': True}
            manifest.write_text(json.dumps(entry), encoding='utf-8')
            with patch.object(build_daily_posters, 'ROOT', root):
                self.assertEqual(build_daily_posters.poster_default_source(date(2026, 11, 9)), source)
                source.write_bytes(b'changed after verification')
                with self.assertRaisesRegex(ValueError, '发生变化'):
                    build_daily_posters.poster_default_source(date(2026, 11, 9))
                with patch.object(build_daily_posters, 'default_source', return_value='backend source'):
                    self.assertEqual(build_daily_posters.poster_default_source(date(2026, 11, 10)), 'backend source')

    def test_daily_capture_keeps_historical_matches_and_counts_duplicate_roles_by_person(self):
        result = summarize(fixture(), date(2026, 11, 7))
        self.assertEqual((result["match_count"], result["participant_picks"]), (1, 10))
        self.assertTrue(result["battle_time_min"].startswith("2026-11-01"))
        miner = next(r for r in result["sides"]["survivor"]["roles"] if r["hero_id"] == 5)
        self.assertEqual((miner["picks"], miner["pick_rate_percent"]), (2, "25.00"))
        self.assertEqual(result["sides"]["hunter"]["sample_picks"], 2)

    def test_same_match_from_multiple_profiles_is_not_counted_again(self):
        source = fixture()
        source["participant_battles"] *= 2
        self.assertEqual(summarize(source, date(2026, 11, 7))["participant_picks"], 10)

    def test_old_snapshot_cannot_be_relabelled_as_today(self):
        with self.assertRaisesRegex(ValueError, "只允许使用"):
            summarize(fixture(), date(2026, 11, 8))

    def test_capture_cannot_span_two_dates_or_have_mismatching_run(self):
        source = fixture()
        source["started_at"] = datetime(2026, 11, 6, 23, tzinfo=CST).timestamp()
        with self.assertRaisesRegex(ValueError, "只允许使用"):
            summarize(source, date(2026, 11, 7))
        source = fixture()
        source["run_id"] = "20261106_113828"
        with self.assertRaisesRegex(ValueError, "批次编号"):
            summarize(source, date(2026, 11, 7))

    def test_legacy_scope_and_incomplete_rosters_are_rejected(self):
        source = fixture()
        source["stat_scope"] = "board_players"
        with self.assertRaisesRegex(ValueError, "全员口径"):
            summarize(source, date(2026, 11, 7))
        source = fixture()
        source["rows"].pop()
        with self.assertRaisesRegex(ValueError, "两榜必须完整"):
            summarize(source, date(2026, 11, 7))

    def test_ai_and_unknown_matches_never_enter_either_ranking(self):
        source = fixture()
        flagged = copy.deepcopy(source["participant_battles"])
        for row in flagged:
            row.update(battle_id="ai", battle_has_ai=True, ai_player_count=1)
        source["participant_battles"] += flagged
        unknown = copy.deepcopy(flagged)
        for row in unknown:
            row.update(battle_id="unknown", battle_has_ai=None, ai_player_count=0, unknown_ai_player_count=1)
        source["participant_battles"] += unknown
        self.assertEqual(summarize(source, date(2026, 11, 7))["participant_picks"], 10)

    def test_percentage_uses_half_up_rounding(self):
        self.assertEqual(percentage(1, 32), "3.13")

    def test_critical_information_cannot_enter_douyin_overlay_gutters(self):
        canvas = Canvas(FONT_DIR / "msyh.ttc", FONT_DIR / "msyhbd.ttc")
        with self.assertRaisesRegex(ValueError, "安全区域"):
            canvas.text(950, 400, "32.48%", 30)
        with self.assertRaisesRegex(ValueError, "安全区域"):
            canvas.text(80, 1300, "最后一名角色", 30)

    def test_all_four_cards_keep_full_rosters_inside_photo_safe_area(self):
        result = render_fixture()
        art = load_art(result)
        fonts = (FONT_DIR / "msyh.ttc", FONT_DIR / "msyhbd.ttc")
        images = [render_cover(result, *fonts, art),
                  *(render(result, camp, *fonts, art) for camp in ("hunter", "survivor")),
                  render_methodology(result, *fonts)]
        self.assertEqual([len(result['sides'][c]['roles']) for c in ('hunter', 'survivor')], [12, 22])
        for im in images:
            self.assertEqual(im.size, SIZE)
            self.assertTrue(im.info['critical_bounds'])
            for x0, y0, x1, y1 in im.info['critical_bounds']:
                self.assertGreaterEqual(x0, SAFE_BOX[0])
                self.assertGreaterEqual(y0, SAFE_BOX[1])
                self.assertLessEqual(x1, SAFE_BOX[2])
                self.assertLessEqual(y1, SAFE_BOX[3])
        for index, camp in enumerate(('hunter', 'survivor'), 1):
            # Five recorded bounds per row: rank, avatar, full name, count, rate.
            self.assertGreaterEqual(len(images[index].info['critical_bounds']),
                                    5 * len(result['sides'][camp]['roles']))
            for check in images[index].info['avatar_scale_checks']:
                self.assertGreater(check['avatar_height'], check['rank_digit_height'])
                self.assertGreaterEqual(check['avatar_box'][0] - check['rank_box'][2], 10)
                self.assertGreaterEqual(check['name_box'][0] - check['avatar_box'][2], 10)
                if check['previous_avatar_gap'] is not None:
                    self.assertGreaterEqual(check['previous_avatar_gap'], 0)
            for check in images[index].info['header_layout_checks']:
                self.assertGreaterEqual(check['portrait_box'][0] - check['comparison_box'][2], 24)
            for check in images[index].info['metric_layout_checks']:
                self.assertGreaterEqual(check['value_top_padding'], 18)
                self.assertGreaterEqual(check['label_bottom_padding'], 10)


def render_fixture():
    """Synthetic counts strictly for layout verification, never publication."""
    catalog = json.loads((ART_DIR / 'avatars.json').read_text(encoding='utf-8'))
    names = json.loads((ART_DIR.parent / 'role_names.json').read_text(encoding='utf-8'))
    result = {'preview_only': True, 'snapshot_date': '2026-11-09', 'match_count': 1000,
              'participant_picks': 10000, 'top_each': 300, 'leaderboard_players': 599,
              'public_players': 300, 'collected_at': '2026-11-09T12:00:00+08:00',
              'battle_time_min': '2026-10-10T10:00:00+08:00',
              'battle_time_max': '2026-11-09T10:00:00+08:00', 'sides': {}}
    for camp in ('hunter', 'survivor'):
        roles = []
        for key, entry in catalog['roles'].items():
            if not key.startswith(camp + ':'):
                continue
            hero = int(key.split(':')[1])
            full = names[entry['name_key'].replace('_NAME', '_FULLNAME')]
            roles.append({'hero_id': hero, 'name': full + '（' + names[entry['name_key']] + '）',
                          'picks': 1500 - len(roles) * 50, 'rank': len(roles) + 1})
        total = sum(r['picks'] for r in roles)
        for role in roles:
            role['pick_rate_percent'] = percentage(role['picks'], total)
        result['sides'][camp] = {'sample_picks': total, 'roles': roles}
    return result


if __name__ == "__main__":
    unittest.main()
