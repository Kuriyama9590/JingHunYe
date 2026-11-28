import copy
import unittest

from analyze_hunter_preferences import role_catalog, summarize_hunter_preferences, summarize_votes


def fixture():
    names = {}
    for hero in (1, 2, 3, 4):
        names['OGC2_DENFENDER_CHAR_NAME' + str(hero)] = 'job' + str(hero)
        names['OGC2_DENFENDER_CHAR_FULLNAME' + str(hero)] = 'person' + str(hero)
    names['OGC2_ATTACKER_CHAR_NAME1'] = 'survivor'
    names['OGC2_ATTACKER_CHAR_FULLNAME1'] = 'survivor-person'
    raw = {}
    for number in range(1, 6):
        people = {}
        for avatar, survivor in [('A', False), ('B', False), ('C', True),
                                 *((f's{i}', True) for i in range(7))]:
            hero = (1 if number == 1 else 2) if avatar == 'A' else (2 if avatar == 'B' else 1)
            extra = {'is_escaper': int(survivor), 'is_win': int(survivor), 'is_tie': 0,
                     'is_ai': int(number == 4 and avatar == 's0'), 'hero_id': hero,
                     'g_avatar_id': avatar, 'hero_id_by_battle_player': hero}
            people[avatar] = {'avatar_id': avatar, 'match_extra_info': extra}
        raw['battle' + str(number)] = {'battle_id': 'battle' + str(number), 'match_type': 1347,
                                      'original_match_type': 1434 if number == 5 else 1347,
                                      'game_start_time': 1794189600, 'player_info': people}
    lists = {
        'phase': 'lists_complete', 'run_id': '20261110_093227', 'top_each': 4,
        'ranks': {'158': [{'rank': n, 'key': a} for n, a in enumerate('ABCD', 1)]},
        'players': {
            'A': {'history_status': 'loaded', 'ranked_battle_ids': ['battle1', 'battle2', 'battle2', 'battle4', 'battle5']},
            'B': {'history_status': 'loaded', 'ranked_battle_ids': ['battle1']},
            'C': {'history_status': 'loaded', 'ranked_battle_ids': ['battle3']},
            'D': {'history_status': 'server_refused', 'reply_errcode': 405},
        },
    }
    details = {'phase': 'details_complete', 'run_id': lists['run_id'], 'battles': raw}
    return lists, details, names


class HunterPreferencesTests(unittest.TestCase):
    def test_exact_fractional_votes_ties_skip_rank_and_zero_roles(self):
        catalog = {h: {'hero_id': h, 'name': str(h)} for h in (1, 2, 3, 4)}
        counts = {'A': {1: 5}, 'B': {2: 10}, 'C': {1: 3, 2: 3},
                  'D': {3: 1}, 'E': {}, 'F': {1: 2, 2: 2, 3: 2}}
        original = copy.deepcopy(counts)
        result = summarize_votes(counts, catalog, 5)
        self.assertEqual((result['eligible_players'], result['total_votes']), (4, 4))
        self.assertEqual([(r['hero_id'], r['votes_exact'], r['rank']) for r in result['roles']],
                         [(1, '11/6', 1), (2, '11/6', 1), (3, '1/3', 3), (4, '0', 4)])
        self.assertEqual(result['roles'][0]['vote_share_percent'], '45.83')
        self.assertEqual(result['players_with_tied_most_used_roles'], 2)
        self.assertEqual(counts, original)

    def test_more_returned_games_do_not_give_a_player_more_votes(self):
        catalog = {h: {'hero_id': h} for h in (1, 2)}
        result = summarize_votes({'many': {1: 100}, 'few': {2: 5}}, catalog, 5)
        self.assertEqual([r['votes_exact'] for r in result['roles']], ['1', '1'])
        self.assertEqual([r['vote_share_percent'] for r in result['roles']], ['50.00', '50.00'])

    def test_personal_history_camp_ai_mode_and_duplicates_control_eligibility(self):
        lists, details, names = fixture()
        original = copy.deepcopy((lists, details, names))
        result = summarize_hunter_preferences(lists, details, names, top=4, minimum_samples=2)
        coverage = result['coverage']
        self.assertEqual((coverage['public_players'], coverage['private_405_players'],
                          coverage['public_with_at_least_one_effective_hunter_sample'],
                          coverage['public_without_effective_hunter_sample'],
                          coverage['public_with_positive_but_below_minimum_samples'],
                          coverage['eligible_players']), (3, 1, 2, 1, 1, 1))
        self.assertEqual((coverage['effective_hunter_picks'], coverage['unique_effective_matches']), (3, 2))
        # A gets one half-vote each for roles 1 and 2; B's unrelated battle2
        # appearance is not added to B's own one returned eligible record.
        self.assertEqual([(r['hero_id'], r['votes_exact']) for r in result['preference']['roles']],
                         [(1, '1/2'), (2, '1/2'), (3, '0'), (4, '0')])
        self.assertEqual(result['minimum_one_sample_sensitivity']['eligible_players'], 2)
        self.assertEqual((lists, details, names), original)

    def test_unknown_status_inconsistent_identity_and_missing_names_are_rejected(self):
        lists, details, names = fixture()
        lists['players']['D']['reply_errcode'] = 500
        with self.assertRaisesRegex(ValueError, 'unknown profile status'):
            summarize_hunter_preferences(lists, details, names, top=4)
        lists, details, names = fixture()
        details['battles']['battle1']['player_info']['A']['match_extra_info']['g_avatar_id'] = 'wrong'
        with self.assertRaisesRegex(ValueError, 'normalization checks'):
            summarize_hunter_preferences(lists, details, names, top=4)
        del names['OGC2_DENFENDER_CHAR_FULLNAME1']
        with self.assertRaisesRegex(ValueError, 'both official'):
            role_catalog(names)


if __name__ == '__main__':
    unittest.main()
