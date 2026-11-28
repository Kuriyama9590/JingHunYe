import unittest
from assemble_top300_policy import apply_policy


class BoardPolicyTests(unittest.TestCase):
    def test_same_player_two_boards_and_asymmetric_ai_filter(self):
        def record(camp, ai, mode=1347):
            return {'avatar_id': 'p', 'camp': camp, 'battle_has_ai': ai,
                    'match_type': 1347, 'original_match_type': mode, 'players_returned': 10,
                    'outcome': 'win', 'hero_id': 1, 'hero_name': 'role'}
        row = {'avatar_id': 'p', 'rank': 1, 'nickname': 'p', 'sample': {}}
        incomplete = {**record('hunter', False), 'players_returned': 9}
        data = {'rows': [{**row, 'camp': 'hunter'}, {**row, 'camp': 'survivor'}],
                'player_battles': [record('hunter', False), record('hunter', True),
                    record('hunter', None), incomplete, record('survivor', True),
                    record('survivor', False, 1349)],
                'top_each': 300, 'finished_at': 0, 'coverage': {}}
        result = apply_policy(data)
        self.assertEqual([r['policy_sample']['games'] for r in result['rows']], [1, 1])
        self.assertEqual({r['board_camp'] for r in result['role_usage']}, {'hunter', 'survivor'})
        self.assertTrue(all(r['pick_rate'] == 1 for r in result['role_totals']))
        strict = apply_policy(data, exclude_ai_both=True)
        self.assertEqual([r['policy_sample']['games'] for r in strict['rows']], [1, 0])
        self.assertIsNone(strict['rows'][1]['policy_sample']['win_rate'])
        self.assertTrue(strict['policy']['exclude_ai_both'])


if __name__ == '__main__':
    unittest.main()
