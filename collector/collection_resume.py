# -*- coding: utf-8 -*-
"""Plan a durable public-history resume without changing existing results.

The module is deliberately compatible with Python 2.7 and Python 3.  It does
not contact the game, retry server errors, or modify the supplied state.
"""
import re

try:
    _string_types = (basestring,)
    _integer_types = (int, long)
except NameError:
    _string_types = (str,)
    _integer_types = (int,)

_TIMEOUT_STATUSES = frozenset((
    'no_response_or_not_public', 'timeout', 'history_timeout', 'query_timeout'))
_KNOWN_PHASES = frozenset((
    'starting', 'querying_boards', 'waiting_board', 'querying_histories',
    'lists_complete', 'connection_lost', 'resuming_after_user_reconnect', 'resuming_saved_histories',
    'stopped_by_collector', 'backing_off_after_server_busy'))
_SUCCESS_CODES = (None, 0, 'SUCCESS')


def _is_integer(value):
    return isinstance(value, _integer_types) and not isinstance(value, bool)


def _has_full_history(entry, avatar):
    found = False
    for field in ('history_response', 'history_response_cache'):
        value = entry.get(field)
        if value is not None and not isinstance(value, dict):
            raise ValueError('Invalid full history payload for ' + avatar + ': ' + field)
        # An explicitly retained empty response is different from no response.
        found = found or isinstance(value, dict)
    return found


def plan_rank_resume(state, run_id, top_each=300):
    """Return IDs to query and preservation counts for one complete roster.

    ``todo`` contains pending profiles, recognised timeouts, and loaded profiles
    that lack both full-response fields.  Known private (numeric 405) profiles
    are retained and never queued.  Non-405 refusals and unknown error states
    raise ValueError so the caller must inspect them instead of retrying.
    """
    if (not isinstance(run_id, _string_types) or
            not re.match(r'^[A-Za-z0-9_]+\Z', run_id)):
        raise ValueError('Invalid collection run_id')
    if not isinstance(state, dict) or state.get('run_id') != run_id:
        raise ValueError('Collection state belongs to a different run_id')
    if not _is_integer(top_each) or not 1 <= top_each <= 300:
        raise ValueError('top_each must be an integer between 1 and 300')
    if not _is_integer(state.get('top_each')) or state['top_each'] != top_each:
        raise ValueError('Collection roster size differs from top_each')
    phase = state.get('phase')
    if phase is not None and phase not in _KNOWN_PHASES:
        raise ValueError('Collection phase requires inspection before resume: ' + str(phase))
    ranks, players = state.get('ranks'), state.get('players')
    if not isinstance(ranks, dict) or set(ranks) != set(('158', '157')):
        raise ValueError('Expected exactly the hunter and survivor leaderboards')
    if not isinstance(players, dict):
        raise ValueError('Missing collection players')

    roster, ordered = set(), []
    for kind in ('158', '157'):
        rows = ranks[kind]
        if not isinstance(rows, list) or len(rows) != top_each:
            raise ValueError('Incomplete leaderboard: ' + kind)
        positions, identities, indexed = set(), set(), []
        for row in rows:
            if not isinstance(row, dict) or not _is_integer(row.get('rank')):
                raise ValueError('Invalid leaderboard rank: ' + kind)
            rank = row['rank']
            if rank in positions or not 1 <= rank <= top_each:
                raise ValueError('Duplicate or invalid leaderboard rank: ' + kind)
            positions.add(rank)
            info = row.get('avatar_info')
            if info is not None and not isinstance(info, dict):
                raise ValueError('Invalid leaderboard avatar_info: ' + kind)
            key, eid = row.get('key'), (info or {}).get('eid')
            if key and eid and key != eid:
                raise ValueError('Leaderboard identity fields disagree: ' + kind)
            avatar = key or eid
            if not isinstance(avatar, _string_types) or not avatar or avatar in identities:
                raise ValueError('Missing or repeated leaderboard player: ' + kind)
            identities.add(avatar)
            indexed.append((rank, avatar))
        if positions != set(range(1, top_each + 1)):
            raise ValueError('Noncontiguous leaderboard: ' + kind)
        for rank, avatar in sorted(indexed):
            if avatar not in roster:
                roster.add(avatar)
                ordered.append(avatar)
    if set(players) != roster:
        raise ValueError('Players do not match the union of both leaderboards')

    todo, retained_loaded, retained_private = [], [], []
    counts = {'total_players': len(ordered), 'retained_loaded': 0,
              'retained_private': 0, 'pending': 0, 'timed_out': 0,
              'loaded_missing_full_response': 0, 'to_query': 0}
    known_statuses = set(('loaded', 'pending', 'server_refused')) | set(_TIMEOUT_STATUSES)
    for avatar in ordered:
        entry = players[avatar]
        if not isinstance(entry, dict):
            raise ValueError('Invalid player state: ' + avatar)
        if 'run_id' in entry and entry['run_id'] != run_id:
            raise ValueError('Player state belongs to a different run_id: ' + avatar)
        status, code = entry.get('history_status'), entry.get('reply_errcode')
        if status not in known_statuses:
            raise ValueError('Unknown history status requires inspection for ' + avatar + ': ' + str(status))
        if code == 405 and not isinstance(code, bool):
            if status == 'loaded':
                raise ValueError('Loaded history contradicts private refusal: ' + avatar)
            retained_private.append(avatar)
            continue
        if status == 'server_refused' or code not in _SUCCESS_CODES:
            raise ValueError('Non-405 server reply requires inspection for ' + avatar + ': ' + str(code))
        if status == 'loaded':
            if _has_full_history(entry, avatar):
                retained_loaded.append(avatar)
                continue
            counts['loaded_missing_full_response'] += 1
        elif status == 'pending':
            counts['pending'] += 1
        else:
            counts['timed_out'] += 1
        todo.append(avatar)
    counts.update(retained_loaded=len(retained_loaded), retained_private=len(retained_private),
                  to_query=len(todo))
    return {'run_id': run_id, 'top_each': top_each, 'todo': todo,
            'retained_loaded': retained_loaded, 'retained_private': retained_private,
            'counts': counts}
