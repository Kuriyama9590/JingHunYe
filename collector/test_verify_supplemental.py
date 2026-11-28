"""Ensure independent publication verification rejects plausible bad reports."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from test_supplemental_statistics import SupplementalFixture
from verify_daily_publication import verify_supplemental


class IndependentSupplementalTests(unittest.TestCase):
    def make_report(self, directory, missing=False, semantics='full-response-per-pick-v2',missing_hunter=False):
        sample = SupplementalFixture(directory)
        sample.source_path = Path(directory) / '全员发布原始汇总.json'
        for battle in sample.raw.values():
            for avatar, person in battle['player_info'].items():
                person['avatar_id'] = avatar
                person['match_extra_info']['g_avatar_id'] = avatar
                extra=person['match_extra_info']
                if semantics=='full-response-per-pick-v3' and extra['is_escaper']==0:
                    extra['hit_count']=10 if extra['hero_id']==8 else 20
                    extra['knockdown_count']=4 if extra['hero_id']==8 else 1
                    # Event lengths and conditional counts deliberately differ.
                    extra['hit_records']=[{'time':999}]*100
                    extra['knock_down_when_decode']=999
        if missing:
            people = sample.raw['battle1']['player_info']
            del people['p0']['match_extra_info']['decryption_progress']
            people['p1']['match_extra_info']['decryption_progress'] = None
            people['p2']['match_extra_info']['decryption_progress'] = 0
        if missing_hunter:
            del sample.raw['battle1']['player_info']['p8']['match_extra_info']['hit_count']
            sample.raw['battle2']['player_info']['p9']['match_extra_info']['hit_count']=None
            sample.raw['battle3']['player_info']['p8']['match_extra_info']['hit_count']=0
        details = sample.save()
        (Path(directory) / 'rank_battles_full.jsonl').write_bytes((Path(directory) / 'raw.jsonl').read_bytes())
        sample.source['full_response_archive']['file'] = 'rank_battles_full.jsonl'
        sample.source_path.write_text(json.dumps(sample.source), encoding='utf-8')
        summary = {
            'run_id': sample.source['run_id'], 'match_count': 3, 'participant_picks': 30,
            'source_sha256': hashlib.sha256(sample.source_path.read_bytes()).hexdigest(),
            'full_response_archive': sample.source['full_response_archive'],
            'sides': {camp: {'roles': [{'hero_id': hero, 'name': 'role' + str(hero)} for hero in heroes]}
                      for camp, heroes in [('hunter', (8, 9)), ('survivor', (5, 6))]},
            'supplemental_statistics': sample.summarize(semantics),
        }
        return details, summary, set(sample.raw)

    def test_genuine_report_preserves_missing_null_zero_and_ties(self):
        with tempfile.TemporaryDirectory() as directory:
            details, summary, valid = self.make_report(directory, missing=True)
            result = verify_supplemental(directory, details, summary, valid)
            self.assertTrue(result['passed'])
            self.assertEqual(result['metric_role_rows_checked'], 8)
            self.assertEqual(result['effective_records_verified'], 30)
            self.assertEqual(len(result['survivor_leaders']['kite']), 2)

    def test_pair_character_name_cannot_drift_from_its_hero_id(self):
        with tempfile.TemporaryDirectory() as directory:
            details, summary, valid = self.make_report(directory)
            summary['supplemental_statistics']['hunter_pairs']['pairs'][0]['names'][0] = 'wrong character'
            with self.assertRaisesRegex(ValueError, 'pair frequencies'):
                verify_supplemental(directory, details, summary, valid)

    def test_timestamp_sum_cannot_replace_control_occurrence_count(self):
        with tempfile.TemporaryDirectory() as directory:
            details, summary, valid = self.make_report(directory,semantics='full-response-per-pick-v1')
            metric = summary['supplemental_statistics']['survivor_metrics']['metrics']['control']
            metric['roles'][0]['total'] = 3600
            metric['roles'][0]['average'] = '300.00'
            with self.assertRaisesRegex(ValueError, 'means, missingness or exact ranks'):
                verify_supplemental(directory, details, summary, valid)

    def test_v2_control_uses_dedicated_count_despite_different_event_leader(self):
        with tempfile.TemporaryDirectory() as directory:
            details,summary,valid=self.make_report(directory)
            result=verify_supplemental(directory,details,summary,valid)
            control=result['survivor_leaders']['control']
            self.assertEqual(result['metric_semantics_version'],'full-response-per-pick-v2')
            self.assertEqual((control[0]['hero_id'],control[0]['average']),(6,'8.00'))

    def test_v1_retains_historical_event_count_semantics(self):
        with tempfile.TemporaryDirectory() as directory:
            details,summary,valid=self.make_report(directory,semantics='full-response-per-pick-v1')
            result=verify_supplemental(directory,details,summary,valid)
            control=result['survivor_leaders']['control']
            self.assertEqual((control[0]['hero_id'],control[0]['average']),(5,'2.00'))

    def test_v2_cannot_substitute_control_event_list_for_count_field(self):
        with tempfile.TemporaryDirectory() as directory:
            details,summary,valid=self.make_report(directory)
            metric=summary['supplemental_statistics']['survivor_metrics']['metrics']['control']
            metric['source_field']='control_hunter_records'
            with self.assertRaisesRegex(ValueError,'field or unit'):
                verify_supplemental(directory,details,summary,valid)

    def test_v3_hunter_metrics_use_own_camp_dedicated_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            details,summary,valid=self.make_report(directory,semantics='full-response-per-pick-v3')
            result=verify_supplemental(directory,details,summary,valid)
            self.assertEqual((result['hunter_picks'],result['hunter_metric_role_rows_checked']),(6,4))
            self.assertEqual((result['hunter_leaders']['hit'][0]['hero_id'],result['hunter_leaders']['hit'][0]['average']),(9,'20.00'))
            self.assertEqual((result['hunter_leaders']['knockdown'][0]['hero_id'],result['hunter_leaders']['knockdown'][0]['average']),(8,'4.00'))

    def test_v3_hunter_missing_null_and_zero_keep_distinct_denominators(self):
        with tempfile.TemporaryDirectory() as directory:
            details,summary,valid=self.make_report(directory,semantics='full-response-per-pick-v3',missing_hunter=True)
            self.assertTrue(verify_supplemental(directory,details,summary,valid)['passed'])
            roles=summary['supplemental_statistics']['hunter_metrics']['metrics']['hit']['roles']
            role=next(row for row in roles if row['hero_id']==8)
            self.assertEqual((role['sample_picks'],role['observed_picks'],role['missing_picks'],role['null_picks'],role['total'],role['average']),
                             (4,2,1,1,10,'5.00'))

    def test_v3_hunter_event_length_or_conditional_field_cannot_replace_counts(self):
        for key,field in [('hit','hit_records'),('knockdown','knock_down_when_decode')]:
            with self.subTest(key=key),tempfile.TemporaryDirectory() as directory:
                details,summary,valid=self.make_report(directory,semantics='full-response-per-pick-v3')
                summary['supplemental_statistics']['hunter_metrics']['metrics'][key]['source_field']=field
                with self.assertRaisesRegex(ValueError,'Hunter metric field or unit'):
                    verify_supplemental(directory,details,summary,valid)

    def test_v3_hunter_denominator_cannot_include_survivor_picks(self):
        with tempfile.TemporaryDirectory() as directory:
            details,summary,valid=self.make_report(directory,semantics='full-response-per-pick-v3')
            summary['supplemental_statistics']['hunter_metrics']['sample_picks']=30
            with self.assertRaisesRegex(ValueError,'Hunter metric sample'):
                verify_supplemental(directory,details,summary,valid)

    def test_v3_must_include_two_hunter_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            details,summary,valid=self.make_report(directory,semantics='full-response-per-pick-v3')
            del summary['supplemental_statistics']['hunter_metrics']
            with self.assertRaisesRegex(ValueError,'missing hunter metrics'):
                verify_supplemental(directory,details,summary,valid)

    def test_tied_exact_means_cannot_be_given_distinct_ranks(self):
        with tempfile.TemporaryDirectory() as directory:
            details, summary, valid = self.make_report(directory)
            metric = summary['supplemental_statistics']['survivor_metrics']['metrics']['kite']
            metric['roles'][1]['rank'] = 2
            with self.assertRaisesRegex(ValueError, 'exact ranks'):
                verify_supplemental(directory, details, summary, valid)

    def test_unavailable_values_cannot_be_added_to_the_average_denominator(self):
        with tempfile.TemporaryDirectory() as directory:
            details, summary, valid = self.make_report(directory, missing=True)
            metric = summary['supplemental_statistics']['survivor_metrics']['metrics']['charge']
            role = next(row for row in metric['roles'] if row['hero_id'] == 5)
            role['observed_picks'] = role['sample_picks']
            role['average'] = '1.50'
            with self.assertRaisesRegex(ValueError, 'missingness'):
                verify_supplemental(directory, details, summary, valid)

    def test_top_three_cannot_be_substituted_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            details, summary, valid = self.make_report(directory)
            pairs = summary['supplemental_statistics']['hunter_pairs']
            pairs['top_three'] = copy.deepcopy(pairs['top_three'][::-1])
            with self.assertRaisesRegex(ValueError, 'top-three'):
                verify_supplemental(directory, details, summary, valid)


if __name__ == '__main__':
    unittest.main()
