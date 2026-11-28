"""Client rank conversion and requested win-or-tie / role-usage metrics."""
import collections
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / 'data'


def score_to_stars(score, camp):
    if type(score) is not int or score < 0:
        raise ValueError('Expected a nonnegative integer rank score')
    table = json.loads((DATA / 'rank_tables.json').read_text('utf-8'))[camp]
    selected = table[0]
    for row in table:
        if score >= row['accumulate_base_star'] + row['no']:
            selected = row
        else:
            break
    return {'qualify_level_no': selected['no'],
            'stars_display': score - selected['accumulate_base_star'] - selected['no']}


def overall_stats(seasons, roles):
    """Sum returned positive season IDs per player and camp; never average rates."""
    grouped = collections.defaultdict(list)
    names = json.loads((DATA / 'role_names.json').read_text('utf-8'))
    for row in seasons:
        grouped[(row['avatar_id'], row['camp'])].append(row)
    role_counts = collections.defaultdict(collections.Counter)
    for row in roles:
        role_counts[(row['avatar_id'], row['camp'])][row['hero_id']] += row['uses']
    result = []
    for (avatar, camp), rows in grouped.items():
        ids = [r['season_id'] for r in rows]
        valid = (len(ids) == len(set(ids)) and all(i > 0 for i in ids) and
                 all(r['counts_valid'] for r in rows))
        games, wins, ties = [sum(r[k] for r in rows) if valid else None for k in ('games', 'wins', 'ties')]
        counts = role_counts[(avatar, camp)]
        recorded = sum(counts.values())
        covered = valid and recorded == games and all(
            not r['games'] or r['hero_usage_covers_all_games'] for r in rows)
        usages = []
        for hero, uses in counts.most_common():
            label = ('OGC2_ATTACKER_CHAR_NAME' if camp == 'survivor' else 'OGC2_DENFENDER_CHAR_NAME') + str(hero)
            usages.append({'hero_id': hero, 'hero_name': names.get(label), 'uses': uses,
                           'share_of_recorded_uses': uses / recorded if recorded else None,
                           'share_of_all_games': uses / games if covered and games else None})
        result.append({'avatar_id': avatar, 'nickname': rows[0]['nickname'], 'camp': camp,
                       'season_ids': sorted(ids), 'scope': 'all returned ranked seasons, same camp',
                       'games': games, 'wins': wins, 'ties': ties,
                       'losses': games - wins - ties if valid else None,
                       'win_rate': (wins + ties) / games if valid and games else None,
                       'win_rate_definition': '(wins + ties) / games',
                       'counts_valid': valid, 'recorded_role_uses': recorded,
                       'role_usage_covers_all_games': bool(covered), 'role_usage': usages})
    return result
