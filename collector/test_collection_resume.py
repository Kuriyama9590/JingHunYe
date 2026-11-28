import copy
import unittest

from collection_resume import plan_rank_resume


RUN = '20261110_093227'


def fixture(top=3):
    hunter = ['hunter_%s' % i for i in range(top - 1)] + ['shared']
    survivor = ['survivor_%s' % i for i in range(top - 1)] + ['shared']
    ranks = {kind: [{'rank': i, 'key': avatar, 'avatar_info': {'eid': avatar}}
                    for i, avatar in enumerate(ids, 1)]
             for kind, ids in [('158', hunter), ('157', survivor)]}
    return {'run_id': RUN, 'top_each': top, 'phase': 'querying_histories',
            'ranks': ranks, 'players': {avatar: {'history_status': 'pending'}
                                      for avatar in hunter + survivor}}


class CollectionResumeTests(unittest.TestCase):
    def test_keeps_full_results_and_private_profiles_without_mutating_any_data(self):
        state = fixture()
        state['players']['hunter_0'] = {'history_status': 'loaded', 'reply_errcode': 'SUCCESS',
            'history_response': {'data': {'new_metric': [0, None, 7]}}, 'ranked_battle_ids': ['battle_1']}
        state['players']['hunter_1'] = {'history_status': 'server_refused', 'reply_errcode': 405,
                                       'reason': 'private'}
        state['players']['shared'] = {'history_status': 'loaded',
                                      'history_response_cache': {'avatar_info': {'unknown_field': 5}}}
        state['players']['survivor_1']['history_status'] = 'no_response_or_not_public'
        original = copy.deepcopy(state)
        result = plan_rank_resume(state, RUN, 3)
        self.assertEqual(state, original)
        self.assertEqual(result['todo'], ['survivor_0', 'survivor_1'])
        self.assertEqual(result['retained_loaded'], ['hunter_0', 'shared'])
        self.assertEqual(result['retained_private'], ['hunter_1'])
        self.assertEqual(result['counts'], {'total_players': 5, 'retained_loaded': 2,
            'retained_private': 1, 'pending': 1, 'timed_out': 1,
            'loaded_missing_full_response': 0, 'to_query': 2})

    def test_loaded_without_full_payload_is_queued_and_dual_board_player_queried_once(self):
        state = fixture()
        state['players']['hunter_0'] = {'history_status': 'loaded', 'ranked_battle_ids': ['keep_me']}
        state['players']['hunter_1'] = {'history_status': 'loaded', 'history_response': None}
        result = plan_rank_resume(state, RUN, 3)
        self.assertEqual(result['counts']['loaded_missing_full_response'], 2)
        self.assertEqual(result['todo'].count('shared'), 1)
        self.assertEqual(state['players']['hunter_0']['ranked_battle_ids'], ['keep_me'])

    def test_explicit_405_is_never_requeried_even_with_stale_timeout_status(self):
        state = fixture()
        state['players']['shared'].update(history_status='timeout', reply_errcode=405)
        result = plan_rank_resume(state, RUN, 3)
        self.assertNotIn('shared', result['todo'])
        self.assertIn('shared', result['retained_private'])

    def test_other_server_refusals_and_unknown_errors_require_inspection(self):
        for update in [{'history_status': 'server_refused', 'reply_errcode': 501},
                       {'history_status': 'pending', 'reply_errcode': 501},
                       {'history_status': 'server_refused'},
                       {'history_status': 'id_mode_length_mismatch'},
                       {'history_status': 'query_error'},
                       {'history_status': 'loaded', 'reply_errcode': 405}]:
            with self.subTest(update=update):
                state = fixture()
                state['players']['shared'].update(update)
                with self.assertRaises(ValueError):
                    plan_rank_resume(state, RUN, 3)
        state = fixture()
        state['phase'] = 'collector_error'
        with self.assertRaisesRegex(ValueError, 'phase'):
            plan_rank_resume(state, RUN, 3)

    def test_mixed_or_invalid_run_and_size_are_rejected(self):
        for change in ['root_run', 'player_run', 'unsafe_run', 'wrong_size']:
            with self.subTest(change=change):
                state = fixture()
                run = RUN
                if change == 'root_run':
                    state['run_id'] = '20261109_135100'
                elif change == 'player_run':
                    state['players']['shared']['run_id'] = '20261109_135100'
                elif change == 'unsafe_run':
                    run = '../another'
                else:
                    state['top_each'] = 2
                with self.assertRaises(ValueError):
                    plan_rank_resume(state, run, 3)

    def test_incomplete_duplicate_or_mismatching_rosters_are_rejected(self):
        for change in ['missing_row', 'duplicate_rank', 'duplicate_player',
                       'missing_player', 'extra_player', 'identity_mismatch']:
            with self.subTest(change=change):
                state = fixture()
                if change == 'missing_row':
                    state['ranks']['158'].pop()
                elif change == 'duplicate_rank':
                    state['ranks']['158'][1]['rank'] = 1
                elif change == 'duplicate_player':
                    state['ranks']['158'][1].update(key='hunter_0', avatar_info={'eid': 'hunter_0'})
                elif change == 'missing_player':
                    del state['players']['shared']
                elif change == 'extra_player':
                    state['players']['outside'] = {'history_status': 'pending'}
                else:
                    state['ranks']['158'][0]['avatar_info']['eid'] = 'different'
                with self.assertRaises(ValueError):
                    plan_rank_resume(state, RUN, 3)

    def test_complete_top300_has_599_unique_players_and_stable_rank_order(self):
        state = fixture(300)
        state['ranks']['158'].reverse()
        state['ranks']['157'].reverse()
        result = plan_rank_resume(state, RUN)
        self.assertEqual(result['counts']['total_players'], 599)
        self.assertEqual(result['counts']['to_query'], 599)
        self.assertEqual(result['todo'][0], 'hunter_0')
        self.assertEqual(result['todo'][299], 'shared')
        self.assertEqual(result['todo'][300], 'survivor_0')

    def test_malformed_full_payload_is_not_silently_requeried(self):
        state = fixture()
        state['players']['shared'].update(history_status='loaded', history_response='corrupt')
        with self.assertRaisesRegex(ValueError, 'payload'):
            plan_rank_resume(state, RUN, 3)


if __name__ == '__main__':
    unittest.main()
