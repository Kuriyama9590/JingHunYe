import collections
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from full_response_archive import FullResponseArchive
from supplemental_statistics import _metric_report, summarize_supplemental


class SupplementalFixture:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.source_path = self.directory / 'source.json'
        self.source = {
            'run_id': '20261110_093227', 'stat_scope': 'all_participants', 'top_each': 1,
            'normalization_checks': [], 'finished_at': 1794273600,
            'rows': [{'avatar_id': 'p8', 'camp': 'hunter', 'sample': {}},
                     {'avatar_id': 'p0', 'camp': 'survivor', 'sample': {}}],
            'player_battles': [], 'participant_battles': [],
        }
        self.raw = {}
        for number, hunters in enumerate(((8, 9), (9, 8), (8, 8)), 1):
            bid = 'battle' + str(number)
            people = {}
            for index in range(10):
                survivor = index < 8
                hero = (5 if index < 4 else 6) if survivor else hunters[index - 8]
                avatar = 'p' + str(index)
                row = {
                    'battle_id': bid, 'avatar_id': avatar,
                    'camp': 'survivor' if survivor else 'hunter', 'hero_id': hero,
                    'hero_name': 'role' + str(hero), 'outcome': 'win' if survivor else 'loss',
                    'source': 'official_battle_history_response', 'battle_has_ai': False,
                    'is_ai': 0, 'ai_player_count': 0, 'unknown_ai_player_count': 0,
                    'players_returned': 10, 'match_type': 1347, 'original_match_type': 1347,
                    'role_audit_status': 'fields_agree',
                    'battle_time_cst': '2026-11-09T10:00:00+08:00',
                }
                self.source['participant_battles'].append(row)
                extra = {
                    'hero_id': hero, 'is_escaper': int(survivor), 'is_ai': 0,
                    'is_win': int(survivor), 'is_tie': 0,
                    'decryption_progress': 2 if hero == 5 else 1,
                    'duration_restraint': 60, 'rescue_count': 0,
                    'add_stun_count': 4 if hero == 5 else 8,
                    'hit_count': (20 if hero == 8 else 30) if not survivor else 9999,
                    'knockdown_count': (8 if hero == 8 else 4) if not survivor else 9999,
                    'control_hunter_records': ([{'avatar_id': 'p8', 'time': 100.0},
                                                {'avatar_id': 'p9', 'time': 200.0}]
                                               if hero == 5 else [{'avatar_id': 'p9', 'time': 999.0}]),
                }
                people[avatar] = {'match_extra_info': extra}
            self.raw[bid] = {'battle_id': bid, 'match_type': 1347, 'original_match_type': 1347,
                             'game_start_time': 1794189600, 'player_info': people}

    def save(self, earlier=None):
        path = self.directory / 'raw.jsonl'
        if path.exists():
            path.unlink()
        archive = FullResponseArchive(str(path), self.source['run_id'])
        index = {}
        if earlier is not None:
            archive.append('battle1', earlier)
        for bid, battle in self.raw.items():
            index[bid] = archive.append(bid, battle)
        details = {
            'run_id': self.source['run_id'], 'battles': copy.deepcopy(self.raw),
            'full_response_index': index, 'full_response_storage': {'records': archive.count},
        }
        self.source['full_response_archive'] = {
            'file': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            'unique_battles': len(self.raw), 'player_records': sum(len(b['player_info']) for b in self.raw.values()),
        }
        (self.directory / 'rank_battles.json').write_text(json.dumps(details), encoding='utf-8')
        self.source_path.write_text(json.dumps(self.source), encoding='utf-8')
        return details

    def summarize(self, metric_semantics_version='full-response-per-pick-v2'):
        return summarize_supplemental(self.source_path, self.source, metric_semantics_version)


class SupplementalStatisticsTests(unittest.TestCase):
    def test_unordered_pair_count_and_control_occurrences_not_timestamp_sum(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            # Duplicate profile returns must have no effect on either denominator.
            sample.source['participant_battles'] *= 2
            sample.save()
            raw_before = (Path(directory) / 'raw.jsonl').read_bytes()
            result = sample.summarize('full-response-per-pick-v1')
            self.assertEqual((result['match_count'], result['participant_picks']), (3, 30))
            self.assertEqual([(p['hero_ids'], p['matches'], p['match_rate_percent'])
                              for p in result['hunter_pairs']['pairs']],
                             [([8, 9], 2, '66.67'), ([8, 8], 1, '33.33')])
            control = result['survivor_metrics']['metrics']['control']
            self.assertEqual((control['total'], control['observed_picks']), (36, 24))
            self.assertEqual((control['leader']['hero_id'], control['leader']['average']), (5, '2.00'))
            self.assertEqual(result['survivor_metrics']['metrics']['rescue']['average'], '0.00')
            self.assertFalse(result['survivor_metrics']['metrics']['kite']['unit_confirmed'])
            self.assertEqual((Path(directory) / 'raw.jsonl').read_bytes(), raw_before)

    def test_missing_null_and_zero_have_distinct_effects_on_denominator(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            people = sample.raw['battle1']['player_info']
            del people['p0']['match_extra_info']['decryption_progress']
            people['p1']['match_extra_info']['decryption_progress'] = None
            people['p2']['match_extra_info']['decryption_progress'] = 0
            sample.save()
            report = sample.summarize()['survivor_metrics']['metrics']['charge']
            role = next(r for r in report['roles'] if r['hero_id'] == 5)
            self.assertEqual((role['sample_picks'], role['observed_picks'], role['missing_picks'],
                              role['null_picks'], role['total'], role['average']),
                             (12, 10, 1, 1, 18, '1.80'))
            self.assertEqual((report['observed_picks'], report['unavailable_picks']), (22, 2))

    def test_no_returned_values_do_not_become_zero_or_ranked(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            for battle in sample.raw.values():
                for person in battle['player_info'].values():
                    extra = person['match_extra_info']
                    if extra['hero_id'] == 5:
                        del extra['decryption_progress']
            sample.save()
            result = sample.summarize()['survivor_metrics']['metrics']['charge']
            role = next(r for r in result['roles'] if r['hero_id'] == 5)
            self.assertEqual((role['total'], role['average'], role['rank']), (None, None, None))
            self.assertEqual(result['leader']['hero_id'], 6)

    def test_excluded_ai_matches_never_enter_additional_charts(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            for row in sample.source['participant_battles']:
                if row['battle_id'] == 'battle1':
                    row['battle_has_ai'], row['ai_player_count'] = True, 1
            # Large excluded values cannot become a champion or affect averages.
            sample.raw['battle1']['player_info']['p0']['match_extra_info']['decryption_progress'] = 99999
            sample.save()
            result = sample.summarize()
            self.assertEqual(result['match_count'], 2)
            self.assertEqual(result['survivor_metrics']['metrics']['charge']['leader']['average'], '2.00')
            self.assertEqual(result['archive_provenance']['unique_battles'], 3)

    def test_only_last_indexed_response_is_authoritative(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            earlier = copy.deepcopy(sample.raw['battle1'])
            earlier['player_info']['p0']['match_extra_info']['decryption_progress'] = 99999
            sample.save(earlier=earlier)
            result = sample.summarize()
            self.assertEqual(result['survivor_metrics']['metrics']['charge']['leader']['average'], '2.00')
            self.assertEqual(result['archive_provenance']['records_retained'], 4)
            self.assertEqual(result['archive_provenance']['indexed_lines_verified'], 3)

    def test_file_checksum_and_index_checksum_are_both_enforced(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            details = sample.save()
            path = Path(directory) / 'raw.jsonl'
            path.write_bytes(path.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'archive checksum'):
                sample.summarize()
            sample.save()
            details['full_response_index']['battle1']['line_sha256'] = '0' * 64
            (Path(directory) / 'rank_battles.json').write_text(json.dumps(details), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'line checksum'):
                sample.summarize()

    def test_effective_identity_and_numeric_schema_cannot_silently_drift(self):
        for field, value, message in [('hero_id', 99, 'role, camp'),
                                       ('rescue_count', True, 'nonnegative integer'),
                                       ('control_hunter_records', [{'avatar_id': 'p8', 'time': -1}], 'timestamp')]:
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                sample = SupplementalFixture(directory)
                sample.raw['battle1']['player_info']['p0']['match_extra_info'][field] = value
                sample.save()
                with self.assertRaisesRegex(ValueError, message):
                    sample.summarize('full-response-per-pick-v1')

    def test_v2_uses_dedicated_numeric_control_count_and_ignores_event_list(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            sample.save()
            result = sample.summarize()
            control = result['survivor_metrics']['metrics']['control']
            self.assertEqual(result['metric_semantics_version'], 'full-response-per-pick-v2')
            self.assertEqual(control['source_field'], 'add_stun_count')
            self.assertEqual((control['total'], control['leader']['hero_id'], control['leader']['average']), (144, 6, '8.00'))
            for battle in sample.raw.values():
                for person in battle['player_info'].values():
                    person['match_extra_info']['control_hunter_records'] = [{'avatar_id': 'p8', 'time': 999999.0}] * 100
            sample.save()
            changed = sample.summarize()['survivor_metrics']['metrics']['control']
            self.assertEqual(changed, control)

    def test_v2_control_missing_null_and_zero_do_not_impute_or_change_denominator(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            people = sample.raw['battle1']['player_info']
            del people['p0']['match_extra_info']['add_stun_count']
            people['p1']['match_extra_info']['add_stun_count'] = None
            people['p2']['match_extra_info']['add_stun_count'] = 0
            sample.save()
            control = sample.summarize()['survivor_metrics']['metrics']['control']
            role = next(r for r in control['roles'] if r['hero_id'] == 5)
            self.assertEqual((role['observed_picks'], role['missing_picks'], role['null_picks'], role['total'], role['average']),
                             (10, 1, 1, 36, '3.60'))

    def test_v3_hunter_metrics_use_dedicated_counts_and_keep_camps_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            # These are deliberately different concepts, not replacements for
            # the game's dedicated total counters.
            for battle in sample.raw.values():
                for person in battle['player_info'].values():
                    extra = person['match_extra_info']
                    extra.update(hit_count_score=60, knockdown_count_score=60,
                                 hit_records=[{'avatar_id': 'p0', 'time': 123456.0}],
                                 knockdown_records=[], knock_down_when_all_hurt_count=99999)
            sample.save()
            result = sample.summarize('full-response-per-pick-v3')
            hunter = result['hunter_metrics']
            self.assertEqual(hunter['sample_picks'], 6)
            hit, knockdown = [hunter['metrics'][key] for key in ('hit', 'knockdown')]
            self.assertEqual((hit['source_field'], hit['total'], hit['observed_picks']), ('hit_count', 140, 6))
            self.assertEqual((hit['leader']['hero_id'], hit['leader']['average']), (9, '30.00'))
            self.assertEqual((knockdown['source_field'], knockdown['total']), ('knockdown_count', 40))
            self.assertEqual((knockdown['leader']['hero_id'], knockdown['leader']['average']), (8, '8.00'))
            self.assertEqual([r['sample_picks'] for r in knockdown['roles']], [4, 2])
            self.assertEqual(result['survivor_metrics']['sample_picks'], 24)

    def test_v3_hunter_missing_null_and_zero_are_not_imputed(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            del sample.raw['battle1']['player_info']['p8']['match_extra_info']['hit_count']
            sample.raw['battle2']['player_info']['p9']['match_extra_info']['hit_count'] = None
            sample.raw['battle3']['player_info']['p8']['match_extra_info']['hit_count'] = 0
            sample.save()
            hit = sample.summarize('full-response-per-pick-v3')['hunter_metrics']['metrics']['hit']
            role = next(r for r in hit['roles'] if r['hero_id'] == 8)
            self.assertEqual((role['sample_picks'], role['observed_picks'], role['missing_picks'], role['null_picks']),
                             (4, 2, 1, 1))
            self.assertEqual((role['total'], role['average']), (20, '10.00'))
            for battle in sample.raw.values():
                for person in battle['player_info'].values():
                    extra = person['match_extra_info']
                    if not extra['is_escaper'] and extra['hero_id'] == 8:
                        extra.pop('knockdown_count')
            sample.save()
            knockdown = sample.summarize('full-response-per-pick-v3')['hunter_metrics']['metrics']['knockdown']
            role = next(r for r in knockdown['roles'] if r['hero_id'] == 8)
            self.assertEqual((role['total'], role['average'], role['rank']), (None, None, None))
            self.assertEqual(knockdown['leader']['hero_id'], 9)

    def test_v3_hunter_excluded_ai_match_cannot_change_champions(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            for row in sample.source['participant_battles']:
                if row['battle_id'] == 'battle1':
                    row['battle_has_ai'], row['ai_player_count'] = True, 1
            sample.raw['battle1']['player_info']['p0']['match_extra_info']['is_ai'] = 1
            sample.raw['battle1']['player_info']['p9']['match_extra_info']['knockdown_count'] = 99999
            sample.raw['battle1']['player_info']['p9']['match_extra_info']['hit_count'] = 99999
            sample.save()
            result = sample.summarize('full-response-per-pick-v3')
            hunter = result['hunter_metrics']
            self.assertEqual((result['match_count'], hunter['sample_picks']), (2, 4))
            self.assertEqual(hunter['metrics']['hit']['total'], 90)
            self.assertEqual(hunter['metrics']['knockdown']['leader']['hero_id'], 8)

    def test_v1_v2_remain_without_hunter_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            # Old archived issues never inspected these fields.
            sample.raw['battle1']['player_info']['p8']['match_extra_info']['hit_count'] = 'new-invalid-schema'
            sample.save()
            for version in ('full-response-per-pick-v1', 'full-response-per-pick-v2'):
                self.assertNotIn('hunter_metrics', sample.summarize(version))
            with self.assertRaisesRegex(ValueError, 'nonnegative integer'):
                sample.summarize('full-response-per-pick-v3')

    def test_v3_hunter_counts_reject_bool_negative_and_fractional_values(self):
        for field, value in (('hit_count', True), ('knockdown_count', -1), ('hit_count', 1.5)):
            with self.subTest(field=field, value=value), tempfile.TemporaryDirectory() as directory:
                sample = SupplementalFixture(directory)
                sample.raw['battle1']['player_info']['p8']['match_extra_info'][field] = value
                sample.save()
                with self.assertRaisesRegex(ValueError, 'nonnegative integer'):
                    sample.summarize('full-response-per-pick-v3')

    def test_control_ranking_regression_for_verified_singer_and_executioner_totals(self):
        names = {('survivor', 23): '小阿娇（歌女）', ('survivor', 20): '比努斯（行刑官）'}
        values = collections.defaultdict(collections.Counter)
        values[23].update({'total': 597, 'observed_picks': 221})
        values[20].update({'total': 51712, 'observed_picks': 3127})
        report = _metric_report('control', {23: 221, 20: 3127}, names, values)
        self.assertEqual([(r['hero_id'], r['average'], r['rank']) for r in report['roles']],
                         [(20, '16.54', 1), (23, '2.70', 2)])

    def test_effective_raw_mode_and_complete_authoritative_index_are_required(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = SupplementalFixture(directory)
            sample.raw['battle1']['original_match_type'] = 999
            sample.save()
            with self.assertRaisesRegex(ValueError, 'different match mode'):
                sample.summarize()
            sample.raw['battle1']['original_match_type'] = 1347
            details = sample.save()
            details['full_response_index']['battle1']['record_index'] = 999
            (Path(directory) / 'rank_battles.json').write_text(json.dumps(details), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'incomplete'):
                sample.summarize()

    def test_ranking_uses_exact_means_and_preserves_true_ties(self):
        counts = {5: 1000, 6: 1000, 7: 2000}
        names = {('survivor', hero): str(hero) for hero in counts}
        values = collections.defaultdict(collections.Counter)
        for hero, total in [(5, 332), (6, 333), (7, 666)]:
            values[hero].update({'total': total, 'observed_picks': counts[hero]})
        result = _metric_report('charge', counts, names, values)
        self.assertEqual([(r['hero_id'], r['average'], r['rank']) for r in result['roles']],
                         [(6, '0.33', 1), (7, '0.33', 1), (5, '0.33', 3)])
        self.assertEqual([r['hero_id'] for r in result['leaders']], [6, 7])


if __name__ == '__main__':
    unittest.main()
