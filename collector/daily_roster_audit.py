# -*- coding: utf-8 -*-
"""Audit a daily native leaderboard read independently of profile histories.

No game access or state mutation.  Compatible with Python 2.7 and Python 3.
``require_complete=False`` relaxes only the collection phase: both rosters and
their native request-page coverage must still be complete.
"""
import datetime
import math
import re

try:
    _string_types = (basestring,)
    _integer_types = (int, long)
except NameError:
    _string_types = (str,)
    _integer_types = (int,)

_SIDES = (('158', 'hunter'), ('157', 'survivor'))


def _integer(value):
    return isinstance(value, _integer_types) and not isinstance(value, bool)


def _started_date(lists):
    run_id, stamp = lists.get('run_id'), lists.get('started_at')
    if (not isinstance(run_id, _string_types) or
            not re.match(r'^[0-9]{8}_[A-Za-z0-9_]+\Z', run_id)):
        raise ValueError('Invalid daily collection run_id')
    if (isinstance(stamp, bool) or not isinstance(stamp, _integer_types + (float,)) or
            stamp <= 0 or (isinstance(stamp, float) and (math.isnan(stamp) or math.isinf(stamp)))):
        raise ValueError('Invalid collection started_at')
    try:
        # Epoch arithmetic avoids the host timezone, time_t limits, and the
        # Python 3-only timezone API while keeping Python 2.7 compatibility.
        beijing = datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=stamp, hours=8)
        run_date = datetime.datetime.strptime(run_id[:8], '%Y%m%d').date()
    except (ValueError, OverflowError, OSError):
        raise ValueError('Invalid collection timestamp or run date')
    if run_date != beijing.date():
        raise ValueError('run_id date differs from started_at Beijing date')
    return beijing


def _read_rosters(lists, top_each):
    ranks, players = lists.get('ranks'), lists.get('players')
    if not isinstance(ranks, dict) or set(ranks) != set(('158', '157')):
        raise ValueError('Expected exactly two native leaderboards')
    if not isinstance(players, dict):
        raise ValueError('Missing leaderboard player dictionary')
    rosters, union = {}, set()
    for kind, side in _SIDES:
        rows = ranks[kind]
        if not isinstance(rows, list) or len(rows) != top_each:
            raise ValueError('Incomplete daily leaderboard: ' + side)
        positions, identities, ordered = set(), set(), []
        for row in rows:
            if not isinstance(row, dict) or not _integer(row.get('rank')):
                raise ValueError('Invalid daily leaderboard rank: ' + side)
            rank = row['rank']
            if rank in positions or not 1 <= rank <= top_each:
                raise ValueError('Repeated or invalid daily leaderboard rank: ' + side)
            positions.add(rank)
            info = row.get('avatar_info')
            if info is not None and not isinstance(info, dict):
                raise ValueError('Invalid daily leaderboard identity data: ' + side)
            key, eid = row.get('key'), (info or {}).get('eid')
            if key and eid and key != eid:
                raise ValueError('Daily leaderboard identity fields disagree: ' + side)
            avatar = key or eid
            if not isinstance(avatar, _string_types) or not avatar or avatar in identities:
                raise ValueError('Missing or repeated daily leaderboard identity: ' + side)
            identities.add(avatar)
            ordered.append((rank, avatar))
        if positions != set(range(1, top_each + 1)):
            raise ValueError('Noncontiguous daily leaderboard: ' + side)
        rosters[side] = [avatar for rank, avatar in sorted(ordered)]
        union.update(identities)
    if set(players) != union:
        raise ValueError('Players do not match the union of both daily leaderboards')
    if any(not isinstance(entry, dict) for entry in players.values()):
        raise ValueError('Invalid daily leaderboard player entry')
    return rosters, union


def _page_coverage(lists, top_each):
    events = lists.get('events')
    if not isinstance(events, list):
        raise ValueError('Missing native leaderboard request events')
    pages = dict((kind, []) for kind, side in _SIDES)
    covered = dict((kind, set()) for kind, side in _SIDES)
    for event in events:
        if not isinstance(event, dict):
            raise ValueError('Invalid collection event')
        if event.get('type') != 'board_page_received':
            continue
        kind = str(event.get('rank_type'))
        if kind not in pages:
            raise ValueError('Unexpected native leaderboard request type')
        start, end, returned = [event.get(key) for key in ('start', 'end', 'returned')]
        if (not all(_integer(value) for value in (start, end, returned)) or
                start < 0 or end < start or end >= top_each or returned < 0):
            raise ValueError('Invalid native leaderboard request page: ' + kind)
        accepted = min(returned, end - start + 1)
        covered[kind].update(range(start, start + accepted))
        pages[kind].append({'start': start, 'end': end, 'returned': returned, 'accepted': accepted})
    expected = set(range(top_each))
    for kind, side in _SIDES:
        missing = expected - covered[kind]
        if missing:
            raise ValueError('Native leaderboard request coverage has missing positions for ' +
                             side + ': ' + ','.join(str(i) for i in sorted(missing)))
    return pages, covered


def audit_roster(lists, require_complete=True, previous=None):
    """Verify a full daily roster and optionally compare its memberships.

    Raw native ``board_page_received`` events must cover zero-based positions
    0..top_each-1 on both sides.  An oversized response only covers the requested
    page length; duplicate pages cannot conceal a missing page.  Membership
    change is reported, never required, since an unchanged daily board is valid.
    """
    if not isinstance(lists, dict):
        raise ValueError('Expected a collection state dictionary')
    if not isinstance(require_complete, bool):
        raise ValueError('require_complete must be boolean')
    top_each = lists.get('top_each')
    if not _integer(top_each) or not 1 <= top_each <= 300:
        raise ValueError('Invalid daily leaderboard size')
    beijing = _started_date(lists)
    if require_complete and lists.get('phase') != 'lists_complete':
        raise ValueError('Daily leaderboard histories are not lists_complete')
    rosters, union = _read_rosters(lists, top_each)
    pages, covered = _page_coverage(lists, top_each)
    sides = {}
    for kind, side in _SIDES:
        sides[side] = {'rank_type': int(kind), 'row_count': len(rosters[side]),
                       'player_ids': rosters[side], 'page_event_count': len(pages[kind]),
                       'covered_positions': sorted(covered[kind]), 'source_pages': pages[kind]}
    report = {'passed': True, 'run_id': lists['run_id'],
              'collection_date': beijing.strftime('%Y-%m-%d'),
              'started_at_beijing': beijing.isoformat() + '+08:00',
              'phase': lists.get('phase'), 'top_each': top_each,
              'unique_players': len(union),
              'native_page_event_count': sum(len(value) for value in pages.values()),
              'sides': sides, 'comparison': {'available': False}}
    if previous is not None:
        prior = audit_roster(previous, require_complete=True)
        if prior['top_each'] != top_each:
            raise ValueError('Previous leaderboard size differs from the current daily scope')
        comparisons = {}
        for kind, side in _SIDES:
            current_ids, previous_ids = rosters[side], prior['sides'][side]['player_ids']
            current_set, previous_set = set(current_ids), set(previous_ids)
            added = [avatar for avatar in current_ids if avatar not in previous_set]
            exited = [avatar for avatar in previous_ids if avatar not in current_set]
            retained = [avatar for avatar in current_ids if avatar in previous_set]
            comparisons[side] = {'new_count': len(added), 'exited_count': len(exited),
                'retained_count': len(retained), 'new_ids': added, 'exited_ids': exited,
                'retained_ids': retained}
        report['comparison'] = {'available': True, 'previous_run_id': prior['run_id'],
            'previous_collection_date': prior['collection_date'], 'sides': comparisons}
    return report
