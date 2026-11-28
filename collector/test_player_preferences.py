import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import player_preferences
from normalize_battle_sample import normalize_battles
from player_preferences import _catalog, _summarize_side, summarize_preferences


def fixture(root):
    names = {}
    for prefix, heroes in [('OGC2_DENFENDER_CHAR_', (1, 2)), ('OGC2_ATTACKER_CHAR_', (1, 3, 4))]:
        for hero in heroes:
            names[prefix + 'NAME' + str(hero)] = prefix + 'job' + str(hero)
            names[prefix + 'FULLNAME' + str(hero)] = prefix + 'person' + str(hero)
    raw = {}
    for number in range(1, 8):
        bid, people = 'battle' + str(number), {}
        for avatar in ['A', 'B', 'C', 'D', *[f's{i}' for i in range(6)]]:
            survivor = avatar not in ('A', 'B')
            hero = ((4 if avatar == 'C' and number > 3 else 3) if survivor else
                    (2 if avatar == 'B' else 1))
            extra = {'hero_id': hero, 'g_avatar_id': avatar, 'hero_id_by_battle_player': hero,
                     'is_escaper': int(survivor), 'is_win': int(survivor), 'is_tie': 0,
                     'is_ai': int(number == 7 and avatar == 's0')}
            people[avatar] = {'avatar_id': avatar, 'match_extra_info': extra}
        raw[bid] = {'battle_id': bid, 'match_type': 1347, 'original_match_type': 1347,
                    'game_start_time': 1794189600, 'player_info': people}
    all_ids = list(raw)
    lists = {
        'run_id': '20261110_093227', 'phase': 'lists_complete', 'top_each': 2,
        'started_at': 1794274546.694214,
        'ranks': {'158': [{'rank': 1, 'key': 'A'}, {'rank': 2, 'key': 'B'}],
                  '157': [{'rank': 1, 'key': 'C'}, {'rank': 2, 'key': 'D'}]},
        'events': [{'type': 'board_page_received', 'rank_type': kind, 'start': 0, 'end': 1, 'returned': 2}
                   for kind in (158, 157)],
        'players': {'A': {'history_status': 'loaded', 'ranked_battle_ids': all_ids + ['battle2']},
                    'B': {'history_status': 'loaded', 'ranked_battle_ids': ['battle1']},
                    'C': {'history_status': 'loaded', 'ranked_battle_ids': all_ids},
                    'D': {'history_status': 'server_refused', 'reply_errcode': 405}},
    }
    details = {'run_id': lists['run_id'], 'phase': 'details_complete', 'battles': raw}
    normalized = normalize_battles(raw, names, {a for b in raw.values() for a in b['player_info']})
    source = {'run_id': lists['run_id'], 'top_each': 2, 'stat_scope': 'all_participants',
              'normalization_checks': [], 'finished_at': 1794281282, 'player_battles': [],
              'rows': [{'camp': camp, 'avatar_id': avatar, 'rank': rank, 'sample': sample}
                       for camp, avatar, rank, sample in [('hunter', 'A', 1, {}), ('hunter', 'B', 2, {}),
                                                          ('survivor', 'C', 1, {}), ('survivor', 'D', 2, None)]],
              'participant_battles': [{**row, 'match_type': 1347, 'original_match_type': 1347,
                                      'players_returned': 10, 'battle_time_cst': '2026-11-09T10:00:00+08:00'}
                                     for row in normalized['battle_players']]}
    directory = root / 'capture'
    directory.mkdir()
    source_path = directory / 'source.json'
    for path, data in [(source_path, source), (directory / 'rank_lists.json', lists),
                        (directory / 'rank_battles.json', details), (root / 'collector/data/role_names.json', names)]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding='utf-8')
    return source_path, source, lists, details


class PlayerPreferencesTests(unittest.TestCase):
    def test_both_camps_use_only_own_histories_and_same_camp_eligible_votes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_path, source, _, _ = fixture(root)
            before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*.json')}
            with patch.object(player_preferences, 'ROOT', root):
                result = summarize_preferences(source_path, source)
            h, s = result['hunter'], result['survivor']
            self.assertEqual((h['public_players'], h['private_players'], h['eligible_players'],
                              h['insufficient_players'], h['low_sample_players']), (2, 0, 1, 1, 1))
            # B appears in six eligible raw matches, but only B's own returned
            # battle1 is allowed. A's duplicate battle2 is counted once.
            self.assertEqual((h['own_effective_picks'], h['eligible_picks']), (7, 6))
            self.assertEqual(h['roles'][0]['exact_votes'], {'numerator': 1, 'denominator': 1})
            self.assertEqual(h['roles'][1]['exact_votes'], {'numerator': 0, 'denominator': 1})
            self.assertEqual((s['public_players'], s['private_players'], s['eligible_players']), (1, 1, 1))
            self.assertEqual([r['exact_votes'] for r in s['roles']],
                             [{'numerator': 1, 'denominator': 2}, {'numerator': 1, 'denominator': 2}])
            self.assertEqual([r['rank'] for r in s['roles']], [1, 1])
            private = s['participants'][1]
            self.assertEqual((private['exclusion_reason'], private['most_used_hero_ids'],
                              private['vote_per_most_used_role']), ('private_405', [], {'numerator': 0, 'denominator': 1}))
            self.assertEqual(before, {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*.json')})

    def test_fractional_thirds_and_equal_player_weight_are_exact(self):
        catalog = {h: str(h) for h in (1, 2, 3, 4)}
        profiles, by_match, effective = {}, {}, set()
        patterns = {'A': [1] * 30, 'B': [2] * 5, 'C': [1, 2, 3] * 2}
        for avatar, heroes in patterns.items():
            bids = []
            for i, hero in enumerate(heroes):
                bid = avatar + str(i)
                bids.append(bid)
                effective.add(bid)
                by_match[bid] = {avatar: {'camp': 'hunter', 'hero_id': hero}}
            profiles[avatar] = {'history_status': 'loaded', 'ranked_battle_ids': bids}
        rows = [{'rank': i, 'key': a} for i, a in enumerate(patterns, 1)]
        result = _summarize_side('hunter', rows, profiles, by_match, effective, catalog, 5)
        self.assertEqual([r['exact_votes'] for r in result['roles']],
                         [{'numerator': 4, 'denominator': 3}, {'numerator': 4, 'denominator': 3},
                          {'numerator': 1, 'denominator': 3}, {'numerator': 0, 'denominator': 1}])
        self.assertEqual([r['rank'] for r in result['roles']], [1, 1, 3, 4])
        self.assertEqual(result['total_votes'], 3)

    def test_public_zero_and_below_minimum_do_not_become_zero_preference_votes(self):
        rows = [{'rank': 1, 'key': 'A'}, {'rank': 2, 'key': 'B'}]
        profiles = {'A': {'history_status': 'loaded', 'ranked_battle_ids': []},
                    'B': {'history_status': 'loaded', 'ranked_battle_ids': ['one']}}
        result = _summarize_side('survivor', rows, profiles, {'one': {'B': {'camp': 'survivor', 'hero_id': 3}}},
                                 {'one'}, {3: 'three', 4: 'four'}, 5)
        self.assertEqual((result['zero_effective_players'], result['low_sample_players'],
                          result['insufficient_players'], result['eligible_players']), (1, 1, 2, 0))
        self.assertEqual([p['exclusion_reason'] for p in result['participants']],
                         ['no_effective_same_camp_matches', 'below_minimum_matches'])
        self.assertTrue(all(r['rank'] is None and r['vote_rate_percent'] is None for r in result['roles']))

    def test_source_membership_drift_and_unrelated_history_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_path, source, lists, _ = fixture(root)
            wrong = copy.deepcopy(source)
            wrong['rows'][0]['rank'] = 2
            source_path.write_text(json.dumps(wrong), encoding='utf-8')
            with patch.object(player_preferences, 'ROOT', root), self.assertRaisesRegex(ValueError, 'membership'):
                summarize_preferences(source_path, wrong)
            source_path.write_text(json.dumps(source), encoding='utf-8')
            lists['players']['A']['ranked_battle_ids'].append('not-returned')
            (source_path.parent / 'rank_lists.json').write_text(json.dumps(lists), encoding='utf-8')
            with patch.object(player_preferences, 'ROOT', root), self.assertRaisesRegex(ValueError, 'absent'):
                summarize_preferences(source_path, source)

    def test_survivor_placeholder_is_excluded_without_changing_original_names(self):
        names = {'OGC2_ATTACKER_CHAR_NAME1': 'placeholder', 'OGC2_ATTACKER_CHAR_FULLNAME1': 'placeholder',
                 'OGC2_ATTACKER_CHAR_NAME2': 'real-job', 'OGC2_ATTACKER_CHAR_FULLNAME2': 'real-person',
                 'OGC2_DENFENDER_CHAR_NAME1': 'hunter-job', 'OGC2_DENFENDER_CHAR_FULLNAME1': 'hunter-person'}
        original = copy.deepcopy(names)
        self.assertEqual(_catalog(names, 'survivor'), {2: 'real-person（real-job）'})
        self.assertEqual(_catalog(names, 'hunter'), {1: 'hunter-person（hunter-job）'})
        self.assertEqual(names, original)

    def test_effective_source_placeholder_record_fails_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_path, source, _, details = fixture(root)
            person = details['battles']['battle1']['player_info']['C']['match_extra_info']
            person['hero_id'], person['hero_id_by_battle_player'] = 1, 1
            # Deliberately leave the publication source unchanged: placeholder
            # diagnosis must be explicit before a generic reconciliation error.
            (source_path.parent / 'rank_battles.json').write_text(json.dumps(details), encoding='utf-8')
            with patch.object(player_preferences, 'ROOT', root), self.assertRaisesRegex(ValueError, 'placeholder role: survivor:1'):
                summarize_preferences(source_path, source)


if __name__ == '__main__':
    unittest.main()
