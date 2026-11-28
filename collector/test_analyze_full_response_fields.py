import json
import tempfile
import unittest
from pathlib import Path

from analyze_full_response_fields import analyze
from full_response_archive import FullResponseArchive


class FullFieldCoverageTests(unittest.TestCase):
    def fixture(self, folder, dynamic_maps=False, mvp_boundaries=False):
        raw = {'battle_id': 'b1', 'match_type': 1347, 'original_match_type': 1347,
               'game_start_time': 1, 'mvp': 'internal-p1', 'new_match_field': [1, 2],
               'player_info': {'p1': {'player_id': 'internal-p1', 'overall_rating': None,
                   'match_extra_info': {'hero_id': 5, 'rescue_count': 0,
                       'decryption_progress': 127, 'cur_game_time': 1000,
                       'identity_v_battle_score': 42, 'future_unknown_metric': 9}}}}
        if dynamic_maps:
            raw['ranking_statistic'] = {'p1': [1], 'p2': [2]}
            raw['lose_credit_point_ids_info'] = {'publicmvpembeddedID': {'credit_point': 4}}
            raw['player_info']['p2'] = {'player_id': 'internal-p2', 'match_extra_info': {'hero_id': 7}}
            for person in raw['player_info'].values():
                person['camp_ids'] = {'5000210': 1}
                person['map_pass_time'] = {'5000210': 439.5}
                person['match_extra_info']['avatar_hero_id'] = {'internal-p1': 5, 'internal-p2': 7}
                person['match_extra_info']['badge_info_dict'] = {'1003': 1, '1012': 2}
                person['future_static_field'] = {'NewFieldThatLooksLikeAnID': {'rescue_bonus': 11}}
        if mvp_boundaries:
            raw['player_info']['p1']['match_extra_info'].update(
                is_mvp=False, mvp_count=1, best_player_score=5, embeddedmvpword=2, best_playerish=3)
            raw['unknown_static_field'] = {'StablemvpWord': 7}
        archive = FullResponseArchive(str(folder / 'rank_battles_full.jsonl'), 'run')
        index = archive.append('b1', raw)
        (folder / 'rank_battles.json').write_text(json.dumps({'run_id': 'run', 'battles': {'b1': raw},
            'full_response_storage': {'records': 1}, 'full_response_index': {'b1': index}}), encoding='utf-8')

    def test_actual_fields_are_inventoried_without_filling_absent_values(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            self.fixture(folder)
            result = analyze(folder)
            self.assertEqual((result['unique_battles'], result['player_records']), (1, 1))
            fields = result['fields']
            self.assertEqual(fields['player.match_extra_info.rescue_count']['zero'], 1)
            self.assertEqual(fields['player.overall_rating']['null'], 1)
            self.assertIn('player.match_extra_info.future_unknown_metric', fields)
            self.assertNotIn('player.damage', fields)
            self.assertIn('player.match_extra_info.decryption_progress', result['metric_field_candidates']['破译'])

    def test_raw_payload_tampering_blocks_verification(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            self.fixture(folder)
            path = folder / 'rank_battles_full.jsonl'
            path.write_bytes(path.read_bytes().replace(b'"rescue_count":0', b'"rescue_count":1'))
            with self.assertRaisesRegex(ValueError, 'checksum'):
                analyze(folder)

    def test_confirmed_dynamic_maps_are_grouped_without_changing_raw_payload(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            self.fixture(folder, dynamic_maps=True)
            raw_path = folder / 'rank_battles_full.jsonl'
            original = raw_path.read_bytes()
            result = analyze(folder)
            fields = result['fields']
            self.assertEqual(raw_path.read_bytes(), original)
            self.assertEqual(result['player_records'], 2)
            self.assertEqual(fields['battle.ranking_statistic.*']['occurrences'], 2)
            self.assertEqual(fields['battle.ranking_statistic.*[]']['occurrences'], 2)
            self.assertEqual(fields['player.match_extra_info.avatar_hero_id.*']['occurrences'], 4)
            for prefix in ('player.camp_ids', 'player.map_pass_time', 'player.match_extra_info.badge_info_dict'):
                self.assertIn(prefix + '.*', fields)
            self.assertFalse(any(key.startswith('battle.ranking_statistic.p') for key in fields))
            self.assertFalse(any('internal-p' in key for key in fields))
            self.assertIn('battle.lose_credit_point_ids_info.*.credit_point', fields)
            self.assertFalse(any('publicmvpembeddedID' in key for key in fields))
            self.assertIn('player.future_static_field.NewFieldThatLooksLikeAnID.rescue_bonus', fields)
            self.assertIn('player.match_extra_info.future_unknown_metric', fields)

    def test_grouped_inventory_does_not_hide_compact_participant_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            self.fixture(folder, dynamic_maps=True)
            path = folder / 'rank_battles.json'
            details = json.loads(path.read_text(encoding='utf-8'))
            details['battles']['b1']['player_info']['p1']['match_extra_info']['hero_id'] = 99
            path.write_text(json.dumps(details), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'participant fields disagree'):
                analyze(folder)

    def test_mvp_candidates_use_field_boundaries_and_not_embedded_id_substrings(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            self.fixture(folder, dynamic_maps=True, mvp_boundaries=True)
            path = folder / 'rank_battles_full.jsonl'
            original = path.read_bytes()
            result = analyze(folder)
            self.assertEqual(path.read_bytes(), original)
            fields = result['fields']
            candidates = result['metric_field_candidates']['MVP']
            self.assertEqual(set(candidates), {
                'battle.mvp', 'player.match_extra_info.is_mvp',
                'player.match_extra_info.mvp_count', 'player.match_extra_info.best_player_score'})
            self.assertIn('battle.lose_credit_point_ids_info.*.credit_point', fields)
            self.assertIn('battle.unknown_static_field.StablemvpWord', fields)
            self.assertIn('player.match_extra_info.embeddedmvpword', fields)
            self.assertIn('player.match_extra_info.best_playerish', fields)


if __name__ == '__main__':
    unittest.main()
