import copy
import json
import tempfile
import unittest
from pathlib import Path

from poster_comparison import attach_comparison, attach_preference_comparison


def snapshot(stamp='2026-11-07'):
    return {'snapshot_date': stamp, 'policy_version': 'all-participants-no-ai-1347-v2', 'top_each': 300,
            'sides': {camp: {'sample_picks': 10000, 'roles': [
                {'hero_id': 1, 'rank': 1, 'picks': 7740, 'pick_rate_percent': '77.40'},
                {'hero_id': 2, 'rank': 2, 'picks': 2260, 'pick_rate_percent': '22.60'}]}
                for camp in ('hunter', 'survivor')}}


def preference_snapshot(stamp='2026-11-10', reverse=False):
    value = snapshot(stamp)
    preferences = {'snapshot_date': stamp, 'semantics_version': 'personal-common-role-v1', 'minimum_matches': 5}
    for camp in ('hunter', 'survivor'):
        roles = [
            {'hero_id': 1, 'rank': 2 if reverse else 1, 'exact_votes': {'numerator': 61 if reverse else 83, 'denominator': 2},
             'vote_rate_percent': '42.36' if reverse else '57.64'},
            {'hero_id': 2, 'rank': 1 if reverse else 2, 'exact_votes': {'numerator': 83 if reverse else 61, 'denominator': 2},
             'vote_rate_percent': '57.64' if reverse else '42.36'},
            {'hero_id': 3, 'rank': 3, 'exact_votes': {'numerator': 0, 'denominator': 1}, 'vote_rate_percent': '0.00'},
        ]
        preferences[camp] = {'board_players': 300, 'eligible_players': 72, 'roles': roles}
    value['player_preferences'] = preferences
    return value


class PosterComparisonTests(unittest.TestCase):
    def test_preference_changes_use_vote_rates_and_include_zero_vote_roles(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'baseline.json'
            path.write_text(json.dumps(preference_snapshot()), encoding='utf-8')
            current = preference_snapshot('2026-11-11', reverse=True)
            attach_preference_comparison(current, path)
            preferences = current['player_preferences']
            self.assertEqual(preferences['comparison']['label'], '较昨日11.10')
            roles = preferences['hunter']['roles']
            self.assertEqual([(r['rank_change'], r['rate_change_pp']) for r in roles],
                             [(-1, '-15.28'), (1, '15.28'), (0, '0.00')])
            self.assertEqual(roles[0]['previous_vote_rate_percent'], '57.64')

    def test_preference_baseline_without_preferences_is_available_for_main_ranks(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'baseline.json'
            path.write_text(json.dumps(snapshot('2026-11-10')), encoding='utf-8')
            current = preference_snapshot('2026-11-11')
            attach_preference_comparison(current, path)
            self.assertFalse(current['player_preferences']['comparison']['available'])

    def test_preference_automatic_baseline_skips_newer_four_image_history(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for stamp, value in [('2026-11-10', snapshot('2026-11-10')),
                                 ('2026-11-09', preference_snapshot('2026-11-09'))]:
                path = root / 'outputs/daily_images' / stamp / 'issue' / '图片数据与口径.json'
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps(value), encoding='utf-8')
            current = preference_snapshot('2026-11-11')
            attach_preference_comparison(current, root=root)
            self.assertEqual(current['player_preferences']['comparison']['label'], '较上期11.09')

    def test_preference_new_role_has_no_invented_previous_rank(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'baseline.json'
            path.write_text(json.dumps(preference_snapshot()), encoding='utf-8')
            current = preference_snapshot('2026-11-11')
            current['player_preferences']['hunter']['roles'][2]['hero_id'] = 4
            attach_preference_comparison(current, path)
            role = current['player_preferences']['hunter']['roles'][2]
            self.assertEqual(role['change_status'], 'new')
            self.assertIsNone(role['rank_change'])
            self.assertIsNone(role['rate_change_pp'])

    def test_automatic_baseline_uses_official_issue_over_layout_previews(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            previous = snapshot('2026-11-09')
            previous['run_id'] = '20261109_135100'
            current = snapshot('2026-11-10')
            for suffix, collected, preview in [('_改版预览', '2026-11-09T17:00:00+08:00', False),
                                               ('_四图', '2026-11-09T15:00:00+08:00', False),
                                               ('_测试', '2026-11-09T18:00:00+08:00', True)]:
                path = root / 'outputs/daily_images/2026-11-09' / (previous['run_id'] + suffix)
                path.mkdir(parents=True)
                value = {**previous, 'collected_at': collected, 'preview_only': preview}
                (path / '图片数据与口径.json').write_text(json.dumps(value), encoding='utf-8')
            attach_comparison(current, root=root)
            self.assertIn('20261109_135100_四图/', current['comparison']['file'])
            self.assertEqual(current['comparison']['label'], '较昨日11.09')

    def compare(self, baseline, current):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'baseline.json'
            path.write_text(json.dumps(baseline), encoding='utf-8')
            attach_comparison(current, path)

    def test_displayed_rate_difference_is_in_percentage_points_and_dates_are_explicit(self):
        previous = snapshot()
        current = snapshot('2026-11-09')
        current['sides']['survivor']['roles'][1].update(picks=2263, pick_rate_percent='22.63')
        current['sides']['survivor']['roles'][0].update(picks=7737, pick_rate_percent='77.37')
        self.compare(previous, current)
        role = current['sides']['survivor']['roles'][1]
        self.assertEqual((role['rank_change'], role['rate_change_pp']), (0, '0.03'))
        self.assertEqual(current['comparison']['label'], '较上期11.07')
        self.assertEqual(current['comparison']['calendar_gap_days'], 2)

    def test_rank_direction_uses_positions_not_percentage_movement(self):
        previous = snapshot()
        current = snapshot('2026-11-08')
        roles = current['sides']['hunter']['roles']
        roles[0].update(rank=2, picks=2260, pick_rate_percent='22.60')
        roles[1].update(rank=1, picks=7740, pick_rate_percent='77.40')
        self.compare(previous, current)
        self.assertEqual([r['rank_change'] for r in roles], [-1, 1])
        self.assertEqual(current['comparison']['label'], '较昨日11.07')

    def test_new_roles_do_not_get_a_fabricated_previous_rank(self):
        previous, current = snapshot(), snapshot('2026-11-09')
        current['sides']['survivor']['roles'][1]['hero_id'] = 3
        self.compare(previous, current)
        role = current['sides']['survivor']['roles'][1]
        self.assertEqual(role['change_status'], 'new')
        self.assertIsNone(role['rank_change'])
        self.assertIsNone(role['rate_change_pp'])

    def test_policy_mismatch_and_incomplete_previous_roster_are_rejected(self):
        current = snapshot('2026-11-09')
        bad = snapshot()
        bad['policy_version'] = 'another-policy'
        with self.assertRaisesRegex(ValueError, '口径'):
            self.compare(bad, current)
        bad = snapshot()
        bad['sides']['hunter']['roles'].pop()
        with self.assertRaisesRegex(ValueError, '不完整'):
            self.compare(bad, current)


if __name__ == '__main__':
    unittest.main()
