import unittest

from leaderboard_samples import build_progress, summarize_player
import test_normalize_battle_sample as fixtures


class LeaderboardSampleTests(unittest.TestCase):
    def test_duplicates_missing_details_and_camp_filtered_denominator(self):
        fixture = fixtures.BattleNormalizationTests()
        raw = {name: fixture.battle(name, name) for name in ('win', 'loss', 'tie')}
        # Same numeric hero ID in opposite camps remains separate.
        result = summarize_player('player0', ['win', 'loss', 'tie', 'tie', 'missing'], raw, {})
        self.assertEqual(result['returned_ranked_ids'], 4)
        self.assertEqual(result['valid_ranked_games'], 3)
        self.assertEqual(result['missing_detail_count'], 1)
        self.assertFalse(result['sample_complete_for_returned_ids'])
        self.assertAlmostEqual(result['overall']['win_rate'], 2/3)
        self.assertEqual(result['by_camp']['hunter']['games'], 0)
        self.assertIsNone(result['by_camp']['hunter']['win_rate'])
        self.assertAlmostEqual(sum(r['usage_share'] for r in result['overall']['role_usage']), 1)

    def test_non_ranked_and_missing_target_are_excluded_from_denominator(self):
        fixture = fixtures.BattleNormalizationTests()
        casual = fixture.battle('casual', 'win')
        casual['match_type'] = 1251
        no_player = fixture.battle('gone', 'win')
        del no_player['player_info']['player0']
        result = summarize_player('player0', ['casual', 'gone'], {'casual': casual, 'gone': no_player}, {})
        self.assertEqual(result['valid_ranked_games'], 0)
        self.assertEqual(result['unusable_or_missing_player_count'], 2)
        self.assertIsNone(result['overall']['win_rate'])

    def test_profile_aggregates_do_not_fill_missing_sample_history(self):
        cache = {'caches': {'personal_cache_helper': {'_cache_data': {}},
                            'billboard_data_dict': {'157': {'0': [{'rank_info': [{'key': 'p', 'score': 603}]}, {}]}}}}
        result = build_progress(cache, {}, {})
        self.assertEqual(result['rows'][0]['stars_display'], 479)
        self.assertEqual(result['rows'][0]['status'], 'history_not_loaded')
        self.assertIsNone(result['rows'][0]['sample_stats'])
        self.assertFalse(result['complete'])


if __name__ == '__main__':
    unittest.main()
