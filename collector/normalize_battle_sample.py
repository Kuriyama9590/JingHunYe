"""Normalize verified official mode-1347 responses without mixing mock data."""
import argparse
import collections
import datetime
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RANKED_MODES = set(json.loads((ROOT / 'data/ranked_modes.json').read_text('utf-8'))['accepted'])


def normalize_battles(raw, role_names, target_ids=()):
    if not isinstance(raw, dict):
        raise ValueError('Expected a dictionary keyed by battle ID')
    battles, players, checks = [], [], []
    groups = {}
    targets = set(target_ids)
    for battle_id, battle in raw.items():
        if not isinstance(battle, dict) or battle.get('match_type') not in RANKED_MODES:
            checks.append({'battle_id': battle_id, 'issue': 'not a client-confirmed ranked mode'})
            continue
        original = battle.get('original_match_type')
        if original is not None and original not in RANKED_MODES:
            checks.append({'battle_id': battle_id, 'issue': 'original match mode disagrees with ranked classification'})
            continue
        if battle.get('battle_id') != battle_id:
            checks.append({'battle_id': battle_id, 'issue': 'response key and battle ID disagree'})
            continue
        info = battle.get('player_info')
        if not isinstance(info, dict):
            checks.append({'battle_id': battle_id, 'issue': 'missing player_info'})
            continue
        camps = collections.Counter()
        outcomes = collections.defaultdict(set)
        ai_flags = [p.get('match_extra_info', {}).get('is_ai') for p in info.values()]
        ai_count = sum(flag == 1 for flag in ai_flags)
        ai_unknown = sum(flag not in (0, 1) for flag in ai_flags)
        has_ai = True if ai_count else (None if ai_unknown else False)
        valid_players = 0
        for avatar_id, player in info.items():
            extra = player.get('match_extra_info', {})
            escape, win, tie = [extra.get(k) for k in ('is_escaper', 'is_win', 'is_tie')]
            hero = extra.get('hero_id')
            if (any(v not in (0, 1) for v in (escape, win, tie)) or win + tie > 1 or
                    not isinstance(hero, int) or hero <= 0 or player.get('avatar_id') != avatar_id):
                checks.append({'battle_id': battle_id, 'avatar_id': avatar_id,
                               'issue': 'missing or inconsistent role/camp/outcome/identity'})
                continue
            camp = 'survivor' if escape else 'hunter'
            outcome = 'tie' if tie else ('win' if win else 'loss')
            name_key = ('OGC2_ATTACKER_CHAR_NAME' if escape else 'OGC2_DENFENDER_CHAR_NAME') + str(hero)
            person_key = ('OGC2_ATTACKER_CHAR_FULLNAME' if escape else 'OGC2_DENFENDER_CHAR_FULLNAME') + str(hero)
            hero_name, person = role_names.get(name_key), role_names.get(person_key)
            hero_label = f'{person}（{hero_name}）' if person and hero_name and person != hero_name else hero_name
            identity_disagrees = extra.get('g_avatar_id') not in (None, '', avatar_id)
            role_disagrees = extra.get('hero_id_by_battle_player') not in (None, hero)
            if (identity_disagrees or role_disagrees) and avatar_id in targets:
                checks.append({'battle_id': battle_id, 'avatar_id': avatar_id,
                               'issue': 'role audit identity or battle-player mapping disagrees'})
                continue
            audit = ('fields_agree' if extra.get('g_avatar_id') == avatar_id and
                     extra.get('hero_id_by_battle_player') == hero else 'optional_audit_fields_missing')
            row = {'battle_id': battle_id, 'avatar_id': avatar_id, 'nickname': player.get('nickname'),
                   'camp': camp, 'hero_id': hero, 'hero_name': hero_name,
                   'hero_person_name': person, 'hero_display_name': hero_label,
                   'outcome': outcome, 'is_ai': extra.get('is_ai'),
                   'battle_has_ai': has_ai, 'ai_player_count': ai_count,
                   'unknown_ai_player_count': ai_unknown, 'role_audit_status': audit,
                   'hero_skin_id': extra.get('hero_skin_id'),
                   'target_player': avatar_id in targets,
                   'source': 'official_battle_history_response'}
            players.append(row)
            valid_players += 1
            camps[camp] += 1
            outcomes[camp].add(outcome)
            # Keep characters with the same numeric ID in different camps apart.
            key = (avatar_id, camp, hero)
            group = groups.setdefault(key, {k: row[k] for k in
                ('avatar_id', 'nickname', 'camp', 'hero_id', 'hero_name', 'target_player')})
            group.setdefault('_battles', set()).add(battle_id)
            group[outcome + 's' if outcome != 'loss' else 'losses'] = group.get(
                outcome + 's' if outcome != 'loss' else 'losses', 0) + 1
        if camps != {'survivor': 8, 'hunter': 2}:
            checks.append({'battle_id': battle_id, 'issue': 'expected eight survivors and two hunters',
                           'camp_counts': dict(camps)})
        allowed = [({'win'}, {'loss'}), ({'loss'}, {'win'}), ({'tie'}, {'tie'})]
        if (outcomes['survivor'], outcomes['hunter']) not in allowed:
            checks.append({'battle_id': battle_id, 'issue': 'camp outcomes do not reconcile'})
        timestamp = battle.get('game_start_time')
        battles.append({'battle_id': battle_id, 'match_type': battle['match_type'],
                        'original_match_type': original,
                        'game_start_time': timestamp,
                        'game_start_time_utc': datetime.datetime.fromtimestamp(
                            timestamp, datetime.timezone.utc).isoformat() if isinstance(timestamp, int) else None,
                        'players_returned': len(info), 'valid_players': valid_players,
                        'camp_counts': dict(camps),
                        'camp_outcomes': {k: sorted(v) for k, v in outcomes.items()}})
    summaries = []
    for group in groups.values():
        games = len(group.pop('_battles'))
        wins, ties, losses = [group.get(k, 0) for k in ('wins', 'ties', 'losses')]
        summaries.append({**group, 'games': games, 'wins': wins, 'ties': ties, 'losses': losses,
                          'sample_win_rate': (wins + ties) / games,
                          'sample_win_rate_definition': '(wins + ties) / games',
                          'sample_pure_win_rate': wins / games,
                          'sample_win_or_tie_rate': (wins + ties) / games,
                          'scope': 'only the returned sample battles; not season or lifetime statistics'})
    return {'confirmed_match_type': 1347, 'accepted_ranked_mode_ids': sorted(RANKED_MODES), 'battle_count': len(battles),
            'battle_player_row_count': len(players), 'battles': battles,
            'battle_players': players, 'player_role_sample_stats': summaries,
            'target_player_role_sample_stats': [r for r in summaries if r['target_player']],
            'checks': checks,
            'limitations': ['This is a three-battle endpoint validation sample, not complete leaderboard collection.',
                            'Sample role win rates must not replace season-wide role win rates.',
                            'A cached profile is not proof that the player is present on the current leaderboard.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('response', type=Path)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    cache = json.loads(args.cache.read_text('utf-8'))
    query = None
    for avatar_id, tabs in cache['caches']['personal_cache_helper']['_cache_data'].items():
        history = tabs.get('paiduihuigu_battle_ids', {}).get('avatar_info', {})
        selected = [bid for bid, mode in zip(history.get('battle_history_list', []),
                                            history.get('battle_type_list', [])) if mode == 1347][:3]
        if selected:
            query = (avatar_id, selected)
            break
    if query is None:
        raise ValueError('No validation query found in source cache')
    raw = json.loads(args.response.read_text('utf-8'))
    if set(raw) != set(query[1]):
        raise ValueError('Returned battle IDs do not exactly match the authorized sample')
    names = json.loads((ROOT / 'data/role_names.json').read_text('utf-8'))
    result = normalize_battles(raw, names, [query[0]])
    result['authorized_sample_ids_match'] = True
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('battle_count', 'battle_player_row_count', 'checks')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
