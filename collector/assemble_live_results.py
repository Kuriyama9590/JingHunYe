"""Join live leaderboard replies to each public profile's returned match sample."""
import argparse
import datetime
import json
from pathlib import Path

from leaderboard_samples import summarize_player
from normalize_battle_sample import normalize_battles
from ranked_metrics import score_to_stars

ROOT = Path(__file__).resolve().parent
CST = datetime.timezone(datetime.timedelta(hours=8))


def assemble(lists, details, names):
    if lists.get('phase') != 'lists_complete' or details.get('phase') != 'details_complete':
        raise ValueError('Both live collection stages must finish before final assembly')
    if lists.get('run_id', '') != details.get('run_id', ''):
        raise ValueError('Roster and details belong to different collection runs')
    raw = details['battles']
    public_ids = [a for a, p in lists['players'].items() if p.get('history_status') == 'loaded']
    normalized = normalize_battles(raw, names, public_ids)
    player_stats = {}
    for avatar, player in lists['players'].items():
        if player.get('history_status') == 'loaded':
            player_stats[avatar] = summarize_player(avatar, player.get('ranked_battle_ids', []), raw, names)
    rows, usages, games = [], [], []
    roster = set()
    for rank_type, camp in [('158', 'hunter'), ('157', 'survivor')]:
        for raw_rank in sorted(lists['ranks'][rank_type], key=lambda x: x['rank']):
            avatar = raw_rank.get('key') or raw_rank.get('avatar_info', {}).get('eid')
            roster.add(avatar)
            profile = lists['players'][avatar]
            base = {'camp': camp, 'rank': raw_rank['rank'], 'avatar_id': avatar,
                    'nickname': profile.get('nickname'), 'score_raw': raw_rank['score'],
                    **score_to_stars(raw_rank['score'], camp)}
            summary = player_stats.get(avatar)
            if summary is None:
                status = profile.get('reason') or profile.get('history_status', '未取得记录')
                rows.append({**base, 'status': status, 'sample': None})
                continue
            status = ('已取得全部返回样本' if summary['sample_complete_for_returned_ids'] else '部分对局详情缺失')
            if summary['returned_ranked_ids'] == 0:
                status = '主页未返回巅峰赛'
            rows.append({**base, 'status': status, 'sample': summary,
                         'same_camp_sample': summary['by_camp'][camp]})
            for role in summary['overall']['role_usage']:
                same_camp_games = summary['by_camp'][role['camp']]['games']
                usages.append({**base, 'board_camp': camp, 'role_camp': role['camp'], **role,
                               'share_of_camp_samples': role['uses'] / same_camp_games if same_camp_games else None})
    # Only export per-player records that came from that player's public history.
    allowed = {avatar: set(lists['players'][avatar].get('ranked_battle_ids', [])) for avatar in player_stats}
    metadata = {b['battle_id']: b for b in normalized['battles']}
    for player in normalized['battle_players']:
        if player['battle_id'] not in allowed.get(player['avatar_id'], set()):
            continue
        match = metadata[player['battle_id']]
        timestamp = match.get('game_start_time')
        games.append({**player, 'target_player': True, 'game_start_time': timestamp,
                      'match_type': match['match_type'], 'original_match_type': match['original_match_type'],
                      'players_returned': match['players_returned'],
                      'battle_time_cst': datetime.datetime.fromtimestamp(timestamp, CST).isoformat()
                      if isinstance(timestamp, int) else None})
    return {'scope': '每位玩家主页返回的全部有效巅峰赛样本',
            'ai_policy': '保留巅峰赛中的人机局，按用户要求提供AI标记供后续剔除，不自动排除',
            'win_rate_definition': '(wins + ties) / valid_sample_games',
            'top_each': lists['top_each'], 'run_id': lists.get('run_id', ''),
            'started_at': lists['started_at'],
            'finished_at': details['finished_at'], 'rows': rows, 'role_usage': usages,
            'player_battles': games, 'unique_battles_returned': len(raw),
            'normalization_checks': normalized['checks'],
            'coverage': {'rank_rows': len(rows), 'unique_players': len(roster),
                         'players_with_public_samples': len(player_stats),
                         'players_without_public_samples': len(roster - set(player_stats)),
                         'valid_player_match_records': len(games)}}


def markdown(data):
    stamp = datetime.datetime.fromtimestamp(data['finished_at'], CST).strftime('%Y-%m-%d %H:%M:%S')
    lines = [f"# 追逃榜各前 {data['top_each']} 名统计", '', f'采集完成：{stamp}（北京时间）。',
             '', '胜平率按每人主页返回且详情有效的全部巅峰赛计算，胜场与平局均计入；未公开战绩留空。保留人机局，AI标记供后续筛除。', '',
             '| 榜单 | 排名 | 昵称 | 星数 | 有效样本 | 胜 | 平 | 负 | 胜平率 | 含AI场次 | 无AI标记场次 | 样本角色使用 | 状态 |',
             '|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|']
    for row in data['rows']:
        sample = row.get('sample')
        overall = sample['overall'] if sample else None
        cells = [('追捕' if row['camp'] == 'hunter' else '逃生'), str(row['rank']),
                 row['nickname'] or '未取得', str(row['stars_display'])]
        cells += [str(overall[k]) if overall else '—' for k in ('games', 'wins', 'ties', 'losses')]
        cells += [f"{overall['win_rate']:.1%}" if overall and overall['win_rate'] is not None else '—']
        cells += [str(overall[k]) if overall else '—' for k in ('games_with_ai', 'games_without_ai_mark')]
        cells += ['、'.join(f"{r.get('hero_display_name') or r['hero_name'] or r['hero_id']} {r['uses']}次" for r in overall['role_usage']) if overall else '—', row['status']]
        lines.append('| ' + ' | '.join(c.replace('|', '/') for c in cells) + ' |')
    lines += ['', f"去重对局 {data['unique_battles_returned']} 场，榜内玩家有效对局记录 {data['coverage']['valid_player_match_records']} 条。", '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lists', type=Path, required=True)
    parser.add_argument('--details', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    lists = json.loads(args.lists.read_text('utf-8'))
    details = json.loads(args.details.read_text('utf-8'))
    names = json.loads((ROOT / 'data/role_names.json').read_text('utf-8'))
    result = assemble(lists, details, names)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    args.output.with_suffix('.md').write_text(markdown(result), encoding='utf-8')
    print(json.dumps(result['coverage']))
    print('Normalization checks:', len(result['normalization_checks']))


if __name__ == '__main__':
    main()
