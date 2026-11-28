import unittest

from normalize_battle_sample import normalize_battles


class BattleNormalizationTests(unittest.TestCase):
    def battle(self, battle_id, survivor_outcome):
        players = {}
        for i in range(10):
            avatar = f'player{i}'
            escape = i < 8
            outcome = survivor_outcome if escape else {'win': 'loss', 'loss': 'win', 'tie': 'tie'}[survivor_outcome]
            players[avatar] = {'avatar_id': avatar, 'nickname': avatar, 'is_winner': 0,
                               'match_extra_info': {'is_escaper': int(escape), 'hero_id': 5,
                                                    'is_win': int(outcome == 'win'),
                                                    'is_tie': int(outcome == 'tie'), 'is_ai': 0}}
        return {'battle_id': battle_id, 'match_type': 1347, 'player_info': players,
                'game_start_time': 1793458332}

    def test_observed_win_loss_tie_cases_and_camp_scoped_character_ids(self):
        raw = {outcome: self.battle(outcome, outcome) for outcome in ('win', 'loss', 'tie')}
        names = {'OGC2_ATTACKER_CHAR_NAME5': '矿工', 'OGC2_DENFENDER_CHAR_NAME5': '困兽'}
        data = normalize_battles(raw, names, ['player0'])
        self.assertEqual(data['checks'], [])
        self.assertEqual(data['battle_player_row_count'], 30)
        survivor = data['target_player_role_sample_stats'][0]
        self.assertEqual((survivor['wins'], survivor['ties'], survivor['losses']), (1, 1, 1))
        self.assertAlmostEqual(survivor['sample_win_rate'], 2/3)
        self.assertAlmostEqual(survivor['sample_pure_win_rate'], 1/3)
        self.assertAlmostEqual(survivor['sample_win_or_tie_rate'], 2/3)
        self.assertEqual({r['hero_name'] for r in data['player_role_sample_stats']}, {'矿工', '困兽'})

    def test_normal_mode_is_not_silently_treated_as_ranked(self):
        raw = self.battle('casual', 'win')
        raw['match_type'] = 1251
        data = normalize_battles({'casual': raw}, {})
        self.assertEqual(data['battle_count'], 0)
        self.assertEqual(data['battle_player_row_count'], 0)
        self.assertEqual(len(data['checks']), 1)

    def test_conflicting_identity_and_win_tie_are_flagged(self):
        raw = self.battle('broken', 'win')
        raw['player_info']['player0']['avatar_id'] = 'someone-else'
        raw['player_info']['player1']['match_extra_info']['is_tie'] = 1
        data = normalize_battles({'broken': raw}, {})
        self.assertEqual(data['battle_player_row_count'], 8)
        self.assertGreaterEqual(len(data['checks']), 3)

    def test_confirmed_ranked_variants_preserve_type_and_reject_conflicting_original_mode(self):
        raw = self.battle('ranked-warm', 'tie')
        raw.update(match_type=1348, original_match_type=1347)
        data = normalize_battles({'ranked-warm': raw}, {})
        self.assertEqual(data['battle_count'], 1)
        self.assertEqual(data['battles'][0]['match_type'], 1348)
        raw['original_match_type'] = 1251
        data = normalize_battles({'ranked-warm': raw}, {})
        self.assertEqual(data['battle_count'], 0)
        self.assertEqual(data['battle_player_row_count'], 0)

    def test_human_target_in_ai_match_is_marked_without_automatic_exclusion(self):
        raw = self.battle('ai-match', 'loss')
        for i in range(8):
            raw['player_info'][f'player{i}']['match_extra_info']['is_ai'] = 1
        data = normalize_battles({'ai-match': raw}, {}, ['player8'])
        target = next(p for p in data['battle_players'] if p['avatar_id'] == 'player8')
        self.assertEqual(target['is_ai'], 0)
        self.assertTrue(target['battle_has_ai'])
        self.assertEqual(target['ai_player_count'], 8)
        self.assertEqual(data['battle_player_row_count'], 10)


if __name__ == '__main__':
    unittest.main()
