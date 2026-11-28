import unittest
from assemble_all_participants import assemble


class AllParticipantTests(unittest.TestCase):
    def battle(self, bid, flagged=False, original=1347):
        players = {}
        for i in range(10):
            survivor = i < 8
            avatar = 'p%s' % i
            players[avatar] = {'avatar_id': avatar, 'nickname': avatar, 'match_extra_info': {
                'is_escaper': int(survivor), 'hero_id': 5 if i in (0, 1) else 6,
                'is_win': int(survivor), 'is_tie': 0, 'is_ai': int(flagged and i == 0)}}
        return {'battle_id': bid, 'match_type': 1347, 'original_match_type': original,
                'game_start_time': 1793458332, 'player_info': players}

    def test_duplicate_roles_count_twice_and_hunter_excludes_ai_matches(self):
        data = assemble({'normal': self.battle('normal'), 'ai': self.battle('ai', True),
                         'warm': self.battle('warm', original=1349)}, {})
        self.assertEqual(data['totals'], {'hunter': 2, 'survivor': 8})
        miner = next(r for r in data['role_totals'] if r['camp'] == 'survivor' and r['hero_id'] == 5)
        self.assertEqual((miner['games'], miner['ai_marked'], miner['ai_unmarked']), (2, 0, 2))
        self.assertEqual(miner['pick_rate'], 2 / 8)
        self.assertEqual(data['audit']['unconfirmed_mode'], 1)


if __name__ == '__main__':
    unittest.main()
