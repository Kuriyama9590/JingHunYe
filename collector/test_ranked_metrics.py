import unittest

from ranked_metrics import overall_stats, score_to_stars


class RankedMetricsTests(unittest.TestCase):
    def test_rank_table_conversion_matches_observed_survivor_screen(self):
        for raw, displayed in [(603, 479), (597, 473), (595, 471), (583, 459)]:
            self.assertEqual(score_to_stars(raw, 'survivor')['stars_display'], displayed)
        # Level 24 starts at accumulated 100 stars + 24 level steps.
        self.assertEqual(score_to_stars(124, 'hunter'), {'qualify_level_no': 24, 'stars_display': 0})
        self.assertEqual(score_to_stars(123, 'hunter')['qualify_level_no'], 23)
        self.assertEqual(score_to_stars(0, 'survivor')['stars_display'], 0)

    def test_total_winrate_is_weighted_and_includes_ties(self):
        rows = [{'avatar_id': 'p', 'nickname': 'n', 'camp': 'hunter', 'season_id': 1,
                 'games': 2, 'wins': 1, 'ties': 1, 'counts_valid': True, 'hero_usage_covers_all_games': True},
                {'avatar_id': 'p', 'nickname': 'n', 'camp': 'hunter', 'season_id': 2,
                 'games': 8, 'wins': 2, 'ties': 1, 'counts_valid': True, 'hero_usage_covers_all_games': True}]
        roles = [{'avatar_id': 'p', 'camp': 'hunter', 'hero_id': 5, 'uses': 10}]
        result = overall_stats(rows, roles)[0]
        self.assertEqual(result['win_rate'], 0.5)
        self.assertEqual(result['role_usage'][0]['hero_name'], '困兽')
        self.assertEqual(result['role_usage'][0]['share_of_all_games'], 1)
        rows[0]['hero_usage_covers_all_games'] = False
        roles[0]['uses'] = 8
        result = overall_stats(rows, roles)[0]
        self.assertFalse(result['role_usage_covers_all_games'])
        self.assertIsNone(result['role_usage'][0]['share_of_all_games'])
        self.assertEqual(result['role_usage'][0]['share_of_recorded_uses'], 1)


if __name__ == '__main__':
    unittest.main()
