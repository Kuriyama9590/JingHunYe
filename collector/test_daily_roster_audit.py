import calendar
import copy
import datetime
import unittest

from daily_roster_audit import audit_roster


def fixture(day='20261110', top=300):
    local = datetime.datetime.strptime(day + ' 09:35:46', '%Y%m%d %H:%M:%S')
    utc = local - datetime.timedelta(hours=8)
    ranks, players, events = {}, {}, []
    for kind, side in [('158', 'hunter'), ('157', 'survivor')]:
        ids = [side + '_%s' % i for i in range(top - 1)] + ['shared']
        ranks[kind] = [{'rank': i, 'key': avatar, 'avatar_info': {'eid': avatar}}
                       for i, avatar in enumerate(ids, 1)]
        players.update({avatar: {'history_status': 'pending'} for avatar in ids})
        for start in range(0, top, 10):
            end = min(start + 9, top - 1)
            events.append({'type': 'board_page_received', 'rank_type': int(kind),
                           'start': start, 'end': end, 'returned': end - start + 1})
    return {'run_id': day + '_093546', 'started_at': calendar.timegm(utc.timetuple()),
            'phase': 'lists_complete', 'top_each': top, 'ranks': ranks,
            'players': players, 'events': events}


class DailyRosterAuditTests(unittest.TestCase):
    def test_full_two_top300_native_reads_are_verified_without_mutation(self):
        state = fixture()
        original = copy.deepcopy(state)
        result = audit_roster(state)
        self.assertEqual(state, original)
        self.assertEqual(result['collection_date'], '2026-11-10')
        self.assertEqual(result['unique_players'], 599)
        self.assertEqual(result['native_page_event_count'], 60)
        for side in ['hunter', 'survivor']:
            self.assertEqual(result['sides'][side]['row_count'], 300)
            self.assertEqual(result['sides'][side]['covered_positions'], list(range(300)))

    def test_old_data_cannot_be_relabelled_with_a_new_run_date(self):
        state = fixture('20261109')
        state['run_id'] = '20261110_093546'
        with self.assertRaisesRegex(ValueError, 'Beijing date'):
            audit_roster(state)

    def test_date_check_uses_beijing_day_across_utc_midnight(self):
        state = fixture()
        state['started_at'] = calendar.timegm(datetime.datetime(2026, 11, 9, 16, 5).timetuple())
        result = audit_roster(state)
        self.assertEqual(result['collection_date'], '2026-11-10')
        self.assertTrue(result['started_at_beijing'].startswith('2026-11-10T00:05:00'))

    def test_missing_native_page_is_rejected_even_with_complete_saved_rosters(self):
        state = fixture()
        state['events'].pop()
        with self.assertRaisesRegex(ValueError, 'missing positions'):
            audit_roster(state)
        # Restoring the count with a duplicate first page does not restore coverage.
        state['events'].append(copy.deepcopy(state['events'][30]))
        self.assertEqual(len(state['events']), 60)
        with self.assertRaisesRegex(ValueError, 'missing positions'):
            audit_roster(state)

    def test_returned_count_is_limited_by_the_requested_page_range(self):
        state = fixture(top=3)
        for event in state['events']:
            event['returned'] = 11
        result = audit_roster(state)
        self.assertEqual(result['sides']['hunter']['source_pages'][0]['accepted'], 3)
        state['events'][0].update(start=0, end=1, returned=3)
        with self.assertRaisesRegex(ValueError, 'missing positions'):
            audit_roster(state)

    def test_in_progress_mode_relaxes_only_phase_not_page_completeness(self):
        state = fixture()
        state['phase'] = 'querying_histories'
        with self.assertRaisesRegex(ValueError, 'lists_complete'):
            audit_roster(state)
        self.assertTrue(audit_roster(state, require_complete=False)['passed'])
        state['events'].pop()
        with self.assertRaisesRegex(ValueError, 'missing positions'):
            audit_roster(state, require_complete=False)

    def test_unchanged_daily_memberships_are_valid(self):
        previous, current = fixture('20261109'), fixture('20261110')
        result = audit_roster(current, previous=previous)
        for side in ['hunter', 'survivor']:
            changes = result['comparison']['sides'][side]
            self.assertEqual((changes['new_count'], changes['exited_count'], changes['retained_count']), (0, 0, 300))
            self.assertEqual(changes['new_ids'], [])

    def test_new_exited_and_retained_members_are_reported_per_side(self):
        previous, current = fixture('20261109', 3), fixture('20261110', 3)
        for kind, side in [('158', 'hunter'), ('157', 'survivor')]:
            old = current['ranks'][kind][0]['key']
            new = side + '_new'
            current['ranks'][kind][0].update(key=new, avatar_info={'eid': new})
            del current['players'][old]
            current['players'][new] = {'history_status': 'pending'}
        result = audit_roster(current, previous=previous)
        for side in ['hunter', 'survivor']:
            changes = result['comparison']['sides'][side]
            self.assertEqual((changes['new_count'], changes['exited_count'], changes['retained_count']), (1, 1, 2))
            self.assertEqual(changes['new_ids'], [side + '_new'])
            self.assertEqual(changes['exited_ids'], [side + '_0'])

    def test_invalid_ranks_identities_or_player_union_are_rejected(self):
        for change in ['duplicate_rank', 'duplicate_identity', 'identity_mismatch',
                       'missing_player', 'extra_player']:
            with self.subTest(change=change):
                state = fixture(top=3)
                if change == 'duplicate_rank':
                    state['ranks']['158'][1]['rank'] = 1
                elif change == 'duplicate_identity':
                    state['ranks']['158'][1].update(key='hunter_0', avatar_info={'eid': 'hunter_0'})
                elif change == 'identity_mismatch':
                    state['ranks']['158'][0]['avatar_info']['eid'] = 'wrong'
                elif change == 'missing_player':
                    del state['players']['shared']
                else:
                    state['players']['outside'] = {}
                with self.assertRaises(ValueError):
                    audit_roster(state)

    def test_malformed_native_events_and_different_comparison_scope_are_rejected(self):
        for update in [{'returned': -1}, {'returned': '10'}, {'start': -1},
                       {'end': 300}, {'rank_type': 1}]:
            with self.subTest(update=update):
                state = fixture()
                state['events'][0].update(update)
                with self.assertRaises(ValueError):
                    audit_roster(state)
        with self.assertRaisesRegex(ValueError, 'size differs'):
            audit_roster(fixture(top=3), previous=fixture('20261109', 2))


if __name__ == '__main__':
    unittest.main()
