"""Regressions for cumulative board self-history usage and performance scope."""
import hashlib
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from verify_weekly_publication import historical_board_sample, metric_tallies


def source(hunters, survivors, histories, run_id):
    members = set(hunters) | set(survivors)
    return {'lists': {
        'run_id': run_id,
        'ranks': {'158': [{'rank': index, 'key': avatar} for index, avatar in enumerate(hunters, 1)],
                  '157': [{'rank': index, 'key': avatar} for index, avatar in enumerate(survivors, 1)]},
        'players': {avatar: {'history_status': 'loaded', 'ranked_battle_ids': histories[avatar]}
                    if avatar in histories else {'history_status': 'server_refused', 'reply_errcode': 405}
                    for avatar in members},
    }, 'details': {}}


def role_names():
    names = {}
    for prefix, heroes in [('OGC2_DENFENDER_CHAR_', (1, 2)), ('OGC2_ATTACKER_CHAR_', (2, 3))]:
        for hero in heroes:
            names[prefix + 'NAME' + str(hero)] = '职业' + str(hero)
            names[prefix + 'FULLNAME' + str(hero)] = '角色' + str(hero)
    return names


class HistoricalBoardSampleTests(unittest.TestCase):
    def compare_producer(self, scan):
        from build_weekly_publication import summarize_board_usage
        originals = [(Path('source' + str(index)), item['lists'], item['details'])
                     for index, item in enumerate(scan['sources'])]
        records = [(bid, avatar, camp, hero, outcome) for bid, people in scan['effective'].items()
                   for avatar, (camp, hero, outcome) in people.items()]
        report, selected = summarize_board_usage(originals, records, role_names())
        independent = historical_board_sample(scan)
        expected = {(bid, avatar, *scan['effective'][bid][avatar])
                    for keys in independent['keys'].values() for bid, avatar in keys}
        self.assertEqual(set(selected), expected)
        self.assertEqual(len(selected), len(expected))
        return report

    def test_departed_member_keeps_previously_collected_own_records(self):
        scan = {'sources': [source(['departed'], [], {'departed': ['old']}, '20261109_135100'),
                            source(['current'], [], {'current': ['new']}, '20261114_103812')],
                'effective': {'old': {'departed': ('hunter', 1, 'win')},
                              'new': {'current': ('hunter', 2, 'win')}}}
        sample = historical_board_sample(scan)
        self.assertEqual(sample['members']['hunter'], {'departed', 'current'})
        self.assertEqual(sample['keys']['hunter'], {('old', 'departed'), ('new', 'current')})
        report = self.compare_producer(scan)
        self.assertEqual(report['hunter']['board_players'], 2)
        self.assertEqual(report['hunter']['sample_picks'], 2)

    def test_single_valid_match_counts_without_a_five_match_threshold(self):
        scan = {'sources': [source(['one'], [], {'one': ['match']}, '20261114_103812')],
                'effective': {'match': {'one': ('hunter', 1, 'win')}}}
        report = self.compare_producer(scan)
        self.assertEqual(report['hunter']['sample_picks'], 1)
        self.assertEqual(report['hunter']['players_with_samples'], 1)
        self.assertEqual(report['hunter']['roles'][0]['picks'], 1)
        self.assertNotIn('minimum_matches', report)

    def test_repeated_snapshots_and_repeated_homepage_ids_count_once(self):
        scan = {'sources': [source(['same'], [], {'same': ['match', 'match']}, '20261109_135100'),
                            source(['same'], [], {'same': ['match']}, '20261114_103812')],
                'effective': {'match': {'same': ('hunter', 1, 'win')}}}
        self.assertEqual(historical_board_sample(scan)['keys']['hunter'], {('match', 'same')})
        report = self.compare_producer(scan)
        self.assertEqual(report['hunter']['sample_picks'], 1)
        self.assertEqual(report['hunter']['participants'][0]['effective_battle_ids'], ['match'])

    def test_membership_and_homepage_must_join_within_the_same_source_and_camp(self):
        scan = {'sources': [source(['switcher'], [], {'switcher': ['old']}, '20261109_135100'),
                            source([], ['switcher'], {'switcher': ['new']}, '20261114_103812')],
                'effective': {'old': {'switcher': ('hunter', 1, 'win')},
                              'new': {'switcher': ('hunter', 2, 'win')}}}
        sample = historical_board_sample(scan)
        self.assertEqual(sample['keys']['hunter'], {('old', 'switcher')})
        self.assertEqual(sample['keys']['survivor'], set())
        report = self.compare_producer(scan)
        self.assertEqual(report['hunter']['sample_picks'], 1)
        self.assertEqual(report['survivor']['sample_picks'], 0)

    def test_high_metric_bystander_does_not_enter_board_performance(self):
        scan = {'sources': [source(['board'], [], {'board': ['match']}, '20261114_103812')],
                'effective': {'match': {'board': ('hunter', 1, 'win'),
                                        'bystander': ('hunter', 2, 'win')}}}
        report = self.compare_producer(scan)
        selected = historical_board_sample(scan)['keys']['hunter']
        retained = {'match': {'board': {'hit_count': 3, 'knockdown_count': 0},
                              'bystander': {'hit_count': 999999, 'knockdown_count': 999999}}}
        counts, totals = metric_tallies(scan['effective'], retained, selected)
        self.assertEqual(report['hunter']['sample_picks'], 1)
        self.assertEqual(dict(counts['hunter']), {1: 1})
        self.assertEqual(totals['hunter']['hit'][1]['total'], 3)
        self.assertEqual(totals['hunter']['hit'][1]['observed_picks'], 1)
        self.assertEqual(totals['hunter']['knockdown'][1]['total'], 0)
        self.assertEqual(set(totals['hunter']['hit']), {1})
        from build_weekly_publication import summarize_metrics
        people = {}
        for avatar, hero, hit, knockdown in [('board', 1, 3, 0), ('bystander', 2, 999999, 999999)]:
            people[avatar] = {'avatar_id': avatar, 'match_extra_info': {
                'hero_id': hero, 'is_escaper': 0, 'is_win': 1, 'is_tie': 0, 'is_ai': 0,
                'hit_count': hit, 'knockdown_count': knockdown,
            }}
        battle = {'battle_id': 'match', 'match_type': 1347, 'original_match_type': 1347,
                  'game_start_time': 1794618000, 'player_info': people}
        record = {'run_id': '20261114_103812', 'battle_id': 'match', 'battle': battle}
        line = (json.dumps(record, ensure_ascii=True) + '\n').encode('ascii')
        details = {'full_response_storage': {'records': 1}, 'battles': {'match': battle},
                   'full_response_index': {'match': {'record_index': 1, 'line_sha256': hashlib.sha256(line).hexdigest()}}}
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as workspace_directory:
            directory = Path(workspace_directory)
            (directory / 'rank_battles_full.jsonl').write_bytes(line)
            original_sources = [(directory, {'run_id': '20261114_103812'}, details)]
            records = [('match', 'board', 'hunter', 1, 'win'), ('match', 'bystander', 'hunter', 2, 'win')]
            metrics = summarize_metrics(original_sources, {('hunter', 1): '角色1', ('hunter', 2): '角色2'},
                                        {'match': '2026-11-14T10:00:00+08:00'}, records, records[:1])
        hunter_metrics = metrics['hunter_metrics']
        self.assertEqual(hunter_metrics['sample_picks'], 1)
        self.assertEqual(hunter_metrics['full_field_picks'], 1)
        self.assertEqual(hunter_metrics['metrics']['hit']['leader']['hero_id'], 1)
        self.assertEqual(hunter_metrics['metrics']['hit']['leader']['average'], '3.00')
        self.assertEqual(metrics['hunter_pairs']['pairs'][0]['hero_ids'], [1, 2])

    def test_weekly_awards_require_a_hundred_observations_per_role_per_metric(self):
        from build_weekly_publication import WEEKLY_PERFORMANCE_MINIMUM_PICKS
        from supplemental_statistics import HUNTER_METRICS, _metric_report
        from verify_daily_publication import verify_metric_group
        from verify_weekly_publication import FIELDS

        minimum = WEEKLY_PERFORMANCE_MINIMUM_PICKS
        self.assertEqual(minimum, 100)
        picks = {1: 100, 2: 100, 3: 100}
        names = {('hunter', hero): str(hero) for hero in picks}
        totals = {
            'hit': {1: Counter(observed_picks=99, missing_picks=1, total=9900),
                    2: Counter(observed_picks=100, total=0), 3: Counter(null_picks=100)},
            'knockdown': {1: Counter(observed_picks=100, total=50), 2: Counter(observed_picks=100, total=50),
                          3: Counter(observed_picks=99, null_picks=1, total=9900)},
        }
        metrics = {key: _metric_report(key, picks, names, values, HUNTER_METRICS, 'hunter',
                                       minimum_observed_picks=minimum) for key, values in totals.items()}
        hit = metrics['hit']
        self.assertEqual([(r['hero_id'], r['rank']) for r in hit['roles']], [(2, 1), (1, None), (3, None)])
        self.assertEqual((hit['leader']['average'], hit['observed_picks'], hit['total']), ('0.00', 199, 9900))
        self.assertEqual([r['hero_id'] for r in metrics['knockdown']['leaders']], [1, 2])
        verify_metric_group({'sample_picks': 300, 'metrics': metrics}, 'hunter', FIELDS['hunter'],
                            picks, totals, names, minimum)
        empty = _metric_report('hit', {1: 100}, names, totals['hit'], HUNTER_METRICS, 'hunter',
                               minimum_observed_picks=minimum)
        self.assertIsNone(empty['leader'])
        self.assertEqual(empty['leaders'], [])


if __name__ == '__main__':
    unittest.main()
