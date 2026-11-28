"""Count all participants in deduplicated matches returned by leaderboard profiles."""
import collections
import datetime
import json
import sys
from pathlib import Path

from normalize_battle_sample import normalize_battles


def assemble(raw, names):
    normalized = normalize_battles(raw, names)
    by_match = collections.defaultdict(list)
    for player in normalized['battle_players']:
        by_match[player['battle_id']].append(player)
    match_by_id = {match['battle_id']: match for match in normalized['battles']}
    invalid_ids = {c['battle_id'] for c in normalized['checks']}
    totals, aggregate, detail = collections.Counter(), {}, []
    audit = collections.Counter()
    for bid, match in match_by_id.items():
        if match['match_type'] != 1347 or match['original_match_type'] != 1347:
            audit['unconfirmed_mode'] += 1
            continue
        people = by_match[bid]
        camps = collections.Counter(p['camp'] for p in people)
        if bid in invalid_ids or match['players_returned'] != 10 or camps != {'hunter': 2, 'survivor': 8}:
            audit['invalid_or_incomplete'] += 1
            continue
        ai_status = people[0]['battle_has_ai']
        include_hunter = ai_status is False
        groups = {camp: [p for p in people if p['camp'] == camp] for camp in ('hunter', 'survivor')}
        for camp, players in groups.items():
            if not include_hunter:
                continue
            totals[camp] += len(players)
            for player in players:
                key = (camp, player['hero_id'])
                r = aggregate.setdefault(key, {'camp': camp, 'hero_id': player['hero_id'],
                    'hero_name': player.get('hero_display_name') or player.get('hero_name') or '未知角色 %s' % player['hero_id'],
                    'games': 0, 'wins': 0, 'ties': 0, 'ai_marked': 0, 'ai_unmarked': 0, 'ai_unknown': 0})
                r['games'] += 1
                r['wins'] += player['outcome'] == 'win'
                r['ties'] += player['outcome'] == 'tie'
                flag = player.get('is_ai')
                r['ai_marked' if flag == 1 else 'ai_unmarked' if flag == 0 else 'ai_unknown'] += 1
        stamp = match.get('game_start_time')
        time_text = datetime.datetime.fromtimestamp(stamp, datetime.timezone(datetime.timedelta(hours=8))).isoformat() if isinstance(stamp, int) else None
        detail.append({'battle_id': bid, 'battle_time_cst': time_text,
            'ai_status': ai_status, 'ai_player_count': people[0]['ai_player_count'],
            'hunter_included': include_hunter,
            'hunter_roles': [p.get('hero_display_name') or p.get('hero_name') or '未知角色 %s' % p['hero_id'] for p in groups['hunter']],
            'survivor_roles': [p.get('hero_display_name') or p.get('hero_name') or '未知角色 %s' % p['hero_id'] for p in groups['survivor']],
            'hunter_outcome': groups['hunter'][0]['outcome'], 'survivor_outcome': groups['survivor'][0]['outcome']})
        if include_hunter:
            audit['survivor_matches'] += 1
            audit['hunter_matches'] += 1
        else:
            audit['ai_or_unknown_excluded'] += 1
    for r in aggregate.values():
        r['camp_sample'] = totals[r['camp']]
        r['pick_rate'] = r['games'] / r['camp_sample']
        r['win_rate'] = (r['wins'] + r['ties']) / r['games']
    return {'scope': 'all participants in unique matches returned by top 300 player histories',
        'mode': 'match_type and original_match_type both 1347',
        'hunter_policy': 'exclude matches with AI or unknown AI flags',
        'survivor_policy': 'exclude matches with AI or unknown AI flags',
        'totals': dict(totals), 'audit': dict(audit), 'role_totals': list(aggregate.values()), 'matches': detail}


if __name__ == '__main__':
    source, dest = map(Path, sys.argv[1:3])
    data = json.loads(source.read_text(encoding='utf8'))
    names = json.loads((Path(__file__).parent / 'data/role_names.json').read_text(encoding='utf8'))
    result = assemble(data['battles'], names)
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps({'totals': result['totals'], 'audit': result['audit']}, ensure_ascii=False))
