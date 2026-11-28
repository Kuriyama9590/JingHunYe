"""Preference report checks must reject votes inflated by unrelated histories."""
import hashlib
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import player_preferences
import verify_daily_publication
from poster_comparison import attach_preference_comparison
from test_player_preferences import fixture


class IndependentPreferenceTests(unittest.TestCase):
    def report(self, root):
        path, source, lists, details = fixture(root)
        source_path = path.parent / '全员发布原始汇总.json'
        source_path.write_bytes(path.read_bytes())
        with patch.object(player_preferences, 'ROOT', root):
            preferences = player_preferences.summarize_preferences(source_path, source)
        summary = {'run_id': source['run_id'], 'snapshot_date': preferences['snapshot_date'],
                   'source_sha256': hashlib.sha256(source_path.read_bytes()).hexdigest(),
                   'player_preferences': preferences}
        return source_path.parent, details, lists, summary, {'battle'+str(i) for i in range(1,7)}

    def comparison_report(self, root):
        args = self.report(root)
        summary = args[3]
        summary.update(top_each=2, policy_version='all-participants-no-ai-1347-v2')
        previous = copy.deepcopy(summary)
        previous['snapshot_date'] = previous['player_preferences']['snapshot_date'] = '2026-11-09'
        path = root / 'previous.json'
        path.write_text(json.dumps(previous), encoding='utf-8')
        attach_preference_comparison(summary, path, root)
        return args

    def test_preference_comparison_is_independently_verified_including_zero_votes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = self.comparison_report(root)
            with patch.object(verify_daily_publication, 'ROOT', root):
                result = verify_daily_publication.verify_preferences(*args)
            self.assertEqual(result['comparison_check']['roles_checked'], 4)
            self.assertEqual(result['comparison_check']['snapshot_date'], '2026-11-09')

    def test_preference_comparison_rejects_invented_delta(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = self.comparison_report(root)
            args[3]['player_preferences']['hunter']['roles'][0]['rate_change_pp'] = '0.01'
            with patch.object(verify_daily_publication, 'ROOT', root), self.assertRaisesRegex(ValueError, 'change differs'):
                verify_daily_publication.verify_preferences(*args)

    def test_duplicate_personal_ids_count_once_and_ties_split_one_vote(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = self.report(root)
            with patch.object(verify_daily_publication, 'ROOT', root):
                result = verify_daily_publication.verify_preferences(*args)
            self.assertTrue(result['passed'])
            self.assertEqual(result['sides']['hunter']['own_effective_picks'], 7)
            self.assertEqual(result['sides']['survivor']['total_votes'], 1)
            self.assertEqual([r['exact_votes'] for r in result['sides']['survivor']['top_three']],
                             [{'numerator':1,'denominator':2},{'numerator':1,'denominator':2}])

    def test_matches_seen_on_others_histories_cannot_qualify_a_member(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = self.report(root)
            # B appears in six effective raw battles but B's own homepage
            # returned just one; copying the other five is not authorized.
            member = args[3]['player_preferences']['hunter']['participants'][1]
            member['effective_matches'] = 6
            member['eligible'] = True
            with patch.object(verify_daily_publication, 'ROOT', root), self.assertRaisesRegex(ValueError, 'participants'):
                verify_daily_publication.verify_preferences(*args)

    def test_tied_roles_cannot_each_receive_a_whole_vote(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = self.report(root)
            side = args[3]['player_preferences']['survivor']
            side['roles'][0]['exact_votes'] = {'numerator':1,'denominator':1}
            side['roles'][0]['display_votes'] = '1.00'
            with patch.object(verify_daily_publication, 'ROOT', root), self.assertRaisesRegex(ValueError, 'roles'):
                verify_daily_publication.verify_preferences(*args)

    def test_private_member_cannot_be_assigned_visible_preferences(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = self.report(root)
            member = args[3]['player_preferences']['survivor']['participants'][1]
            member['most_used_hero_ids'] = [1]
            with patch.object(verify_daily_publication, 'ROOT', root), self.assertRaisesRegex(ValueError, 'participants'):
                verify_daily_publication.verify_preferences(*args)


if __name__ == '__main__':
    unittest.main()
