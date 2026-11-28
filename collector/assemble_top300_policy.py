"""Apply board-specific and verified-mode sampling to assembled live results."""
import argparse
import collections
import json
from pathlib import Path


def apply_policy(data, *, exclude_ai_both=False):
    by_player = collections.defaultdict(list)
    for record in data['player_battles']:
        by_player[record['avatar_id']].append(record)
    rows, roles, aggregate, audit = [], [], {}, collections.Counter()
    for row in data['rows']:
        camp, avatar = row['camp'], row['avatar_id']
        if row.get('sample') is None:
            rows.append({**row, 'policy_sample': None})
            continue
        eligible = []
        for game in by_player[avatar]:
            if game['camp'] != camp:
                audit[(camp, 'other_camp')] += 1
            elif game.get('original_match_type') != 1347 or game.get('match_type') != 1347:
                audit[(camp, 'unconfirmed_original_mode')] += 1
            elif (camp == 'hunter' or exclude_ai_both) and (game.get('battle_has_ai') is not False or game.get('players_returned') != 10):
                audit[(camp, 'ai_or_unknown')] += 1
            else:
                eligible.append(game)
                audit[(camp, 'included')] += 1
        wins = sum(g['outcome'] == 'win' for g in eligible)
        ties = sum(g['outcome'] == 'tie' for g in eligible)
        n = len(eligible)
        rows.append({**row, 'policy_sample': {'games': n, 'wins': wins, 'ties': ties,
            'losses': n - wins - ties, 'win_rate': (wins + ties) / n if n else None}})
        grouped = collections.defaultdict(list)
        for game in eligible:
            grouped[game['hero_id']].append(game)
        for hero, games in grouped.items():
            w = sum(g['outcome'] == 'win' for g in games)
            t = sum(g['outcome'] == 'tie' for g in games)
            first = games[0]
            roles.append({'board_camp': camp, 'rank': row['rank'], 'avatar_id': avatar,
                'nickname': row['nickname'], 'hero_id': hero, 'hero_name': first.get('hero_display_name') or first.get('hero_name') or ('未知角色 %s' % hero),
                'games': len(games), 'camp_sample': n, 'pick_rate': len(games) / n,
                'wins': w, 'ties': t, 'win_rate': (w + t) / len(games)})
            key = (camp, hero)
            entry = aggregate.setdefault(key, {'camp': camp, 'hero_id': hero, 'hero_name': roles[-1]['hero_name'],
                                              'games': 0, 'wins': 0, 'ties': 0})
            entry['games'] += len(games)
            entry['wins'] += w
            entry['ties'] += t
    totals = collections.Counter()
    for row in rows:
        if row['policy_sample']:
            totals[row['camp']] += row['policy_sample']['games']
    for item in aggregate.values():
        item['camp_sample'] = totals[item['camp']]
        item['pick_rate'] = item['games'] / item['camp_sample']
        item['win_rate'] = (item['wins'] + item['ties']) / item['games']
    return {'policy': {'mode': 'match_type and original_match_type both 1347; other variants remain unconfirmed',
        'hunter': 'matching camp, ten returned players, no AI mark and no unknown AI mark',
        'survivor': ('matching camp, ten returned players, no AI mark and no unknown AI mark' if exclude_ai_both else 'matching camp; AI mark does not exclude'),
        'exclude_ai_both': exclude_ai_both, 'win_rate': '(wins + ties) / games'},
        'top_each': data['top_each'], 'finished_at': data['finished_at'], 'rows': rows,
        'role_usage': roles, 'role_totals': list(aggregate.values()),
        'audit': [{'board_camp': c, 'reason': r, 'records': n} for (c, r), n in sorted(audit.items())],
        'source_coverage': data['coverage']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--exclude-ai-both', action='store_true')
    args = parser.parse_args()
    result = apply_policy(json.loads(args.input.read_text(encoding='utf-8')), exclude_ai_both=args.exclude_ai_both)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result['audit'], ensure_ascii=False))
