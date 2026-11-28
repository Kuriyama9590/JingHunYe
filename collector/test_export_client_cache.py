import unittest

from export_client_cache import export_cache


class ExportClientCacheTests(unittest.TestCase):
    def source(self, stats):
        return {'caches': {'personal_cache_helper': {'_cache_data': {
            'player': {'danzaidangan': {'avatar_info': {'nickname': 'sample'}},
                       'zhanjixiangqing': {'avatar_info': {'identity_v_rank_season_stats': {
                           'escape_season_stats': {'9': stats}}}},
                       'paiduihuigu_battle_ids': {'avatar_info': {
                           'battle_history_list': ['ranked', 'casual'],
                           'battle_type_list': [1347, 1251]}}}}},
            'billboard_data_dict': {'157': {'0': [{'rank_info': [None, {'key': 'player', 'score': 603}]}, {}]}}}}

    def test_win_and_nonloss_rates_are_distinct_and_roles_do_not_inherit_winrate(self):
        stats = {'play_times': 883, 'win_times': 613, 'tie_times': 67, 'hero_use_count': {'16': 645, '5': 238}}
        data = export_cache(self.source(stats))
        season = data['player_season_stats'][0]
        self.assertEqual(season['losses'], 203)
        self.assertAlmostEqual(season['win_rate'], 680/883)
        self.assertAlmostEqual(season['pure_win_rate'], 613/883)
        self.assertAlmostEqual(season['win_or_tie_rate'], 680/883)
        self.assertTrue(season['hero_usage_covers_all_games'])
        self.assertTrue(all(row['role_win_rate'] is None for row in data['role_usage']))

    def test_sparse_rank_cache_and_raw_score_are_preserved(self):
        data = export_cache(self.source({'play_times': 0, 'win_times': 0, 'tie_times': 0}))
        rank = data['leaderboard_cache_rows'][0]
        self.assertEqual(rank['rank'], 2)
        self.assertEqual(rank['score_raw'], 603)
        self.assertEqual(rank['stars_display'], 479)
        self.assertIsNone(data['player_season_stats'][0]['win_rate'])
        self.assertEqual([r['battle_id'] for r in data['ranked_battle_index']], ['ranked'])

    def test_inconsistent_outcomes_are_flagged_instead_of_generating_a_winrate(self):
        data = export_cache(self.source({'play_times': 2, 'win_times': 2, 'tie_times': 1}))
        self.assertEqual(len(data['checks']), 1)
        self.assertIsNone(data['player_season_stats'][0]['losses'])
        self.assertIsNone(data['player_season_stats'][0]['win_rate'])


if __name__ == '__main__':
    unittest.main()
