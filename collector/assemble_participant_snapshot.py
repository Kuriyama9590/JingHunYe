"""Expand one completed leaderboard capture to all participants per unique match."""
import argparse
import collections
import datetime
import json
from pathlib import Path

from assemble_all_participants import assemble
from normalize_battle_sample import normalize_battles

ROOT = Path(__file__).resolve().parent
CST = datetime.timezone(datetime.timedelta(hours=8))


def expand(board_source, details, names):
    if board_source.get('run_id', '') != details.get('run_id', '') or details.get('phase') != 'details_complete':
        raise ValueError('Completed source and details must belong to the same run')
    raw = details['battles']
    targets = {avatar for battle in raw.values() for avatar in battle['player_info']}
    normalized = normalize_battles(raw, names, targets)
    if normalized['checks']:
        raise ValueError('Participant normalization checks failed')
    matches = {row['battle_id']: row for row in normalized['battles']}
    people = []
    for row in normalized['battle_players']:
        battle = matches[row['battle_id']]
        stamp = battle['game_start_time']
        people.append({**row, 'match_type': battle['match_type'],
                       'original_match_type': battle['original_match_type'],
                       'players_returned': battle['players_returned'],
                       'battle_time_cst': datetime.datetime.fromtimestamp(stamp, CST).isoformat()})
    source = {**board_source, 'stat_scope': 'all_participants', 'participant_battles': people,
              'scope': 'all participants in deduplicated matches returned by public leaderboard profiles',
              'ai_policy': '统计剔除含AI或未知AI标记的对局；原始明细保留标记供复核',
              'normalization_checks': normalized['checks']}
    result = assemble(raw, names)
    included = {row['battle_id'] for row in result['matches'] if row['hunter_included']}
    result.update(stat_scope='all_participants', finished_at=board_source['finished_at'],
                  participants=[row for row in people if row['battle_id'] in included])
    # Preserve every distinct player, including repeated roles in the same match.
    keys = {(row['battle_id'], row['avatar_id']) for row in result['participants']}
    if len(keys) != len(result['participants']):
        raise ValueError('Duplicate player identity in full-match output')
    return source, result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--board-source', type=Path, required=True)
    parser.add_argument('--details', type=Path, required=True)
    parser.add_argument('--source-output', type=Path, required=True)
    parser.add_argument('--stats-output', type=Path, required=True)
    args = parser.parse_args()
    names = json.loads((ROOT/'data/role_names.json').read_text(encoding='utf-8'))
    source, result = expand(json.loads(args.board_source.read_text(encoding='utf-8')),
                            json.loads(args.details.read_text(encoding='utf-8')), names)
    args.source_output.write_text(json.dumps(source, ensure_ascii=False, indent=2), encoding='utf-8')
    args.stats_output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'totals': result['totals'], 'participants': len(result['participants']),
                      'roles': len(result['role_totals']), 'matches': len({r['battle_id'] for r in result['participants']})}))
