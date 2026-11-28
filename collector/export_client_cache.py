"""Export only the requested game statistics from the recovered local cache."""
import argparse
import datetime
import json
from pathlib import Path

from ranked_metrics import overall_stats, score_to_stars


def export_cache(source, role_names=None):
    if role_names is None:
        names_path = Path(__file__).resolve().parent / 'data/role_names.json'
        role_names = json.loads(names_path.read_text('utf-8')) if names_path.exists() else {}
    personal = source['caches']['personal_cache_helper']['_cache_data']
    players, seasons, roles, battles = [], [], [], []
    checks = []
    for avatar_id, tabs in personal.items():
        home = tabs.get('danzaidangan', {})
        avatar = home.get('avatar_info', {})
        zone = home.get('zone_info', {})
        nickname = avatar.get('nickname') or zone.get('nickname')
        nid = avatar.get('nid') or zone.get('nid')
        details = tabs.get('zhanjixiangqing', {}).get('avatar_info', {})
        players.append({'avatar_id': avatar_id, 'nickname': nickname, 'nid': nid,
                        'ranked_stats_available': bool(details.get('identity_v_rank_season_stats')),
                        'source': 'client_public_profile_cache'})
        stats = details.get('identity_v_rank_season_stats', {})
        for key, camp in [('escape_season_stats', 'survivor'), ('chase_season_stats', 'hunter')]:
            for season_id, stat in stats.get(key, {}).items():
                if not isinstance(stat, dict):
                    continue
                games, wins, ties = [stat.get(k) for k in ('play_times', 'win_times', 'tie_times')]
                valid = all(isinstance(v, int) and v >= 0 for v in (games, wins, ties)) and wins + ties <= games
                uses = stat.get('hero_use_count', {})
                coverage = sum(v for v in uses.values() if isinstance(v, int)) if isinstance(uses, dict) else None
                base = {'avatar_id': avatar_id, 'nickname': nickname, 'season_id': int(season_id), 'camp': camp}
                seasons.append({**base, 'games': games, 'wins': wins, 'ties': ties,
                                'losses': games-wins-ties if valid else None,
                                'win_rate': (wins+ties)/games if valid and games else None,
                                'win_rate_definition': '(wins + ties) / games',
                                'pure_win_rate': wins/games if valid and games else None,
                                'win_or_tie_rate': (wins+ties)/games if valid and games else None,
                                'hero_usage_total': coverage,
                                'hero_usage_covers_all_games': coverage == games if games else None,
                                'counts_valid': valid})
                if isinstance(uses, dict):
                    for hero_id, count in uses.items():
                        name_key = ('OGC2_ATTACKER_CHAR_NAME' if camp == 'survivor' else 'OGC2_DENFENDER_CHAR_NAME') + str(hero_id)
                        roles.append({**base, 'hero_id': int(hero_id), 'uses': count,
                                      'hero_name_key': name_key, 'hero_name': role_names.get(name_key),
                                      'share_of_player_camp_games': count/games if games else None,
                                      'role_win_rate': None,
                                      'role_win_rate_status': 'requires per-match role and outcome'})
                if not valid:
                    checks.append({**base, 'issue': 'win/tie/total reconciliation failed'})
        history = tabs.get('paiduihuigu_battle_ids', {}).get('avatar_info', {})
        ids, modes = history.get('battle_history_list', []), history.get('battle_type_list', [])
        for bid, mode in zip(ids, modes):
            if mode == 1347:
                battles.append({'avatar_id': avatar_id, 'nickname': nickname, 'battle_id': bid,
                                'match_type': mode, 'details_fetched': False})
    ranks = []
    board = source['caches'].get('billboard_data_dict', {})
    for rank_type, camp in [('157', 'survivor'), ('158', 'hunter')]:
        info = board.get(rank_type, {}).get('0')
        if not isinstance(info, list) or not info or not isinstance(info[0], dict):
            continue
        for index, row in enumerate(info[0].get('rank_info', [])):
            if not isinstance(row, dict):
                continue
            avatar_id = row.get('key') or row.get('avatar_info', {}).get('eid')
            nickname = next((p['nickname'] for p in players if p['avatar_id'] == avatar_id), None)
            conversion = score_to_stars(row['score'], camp) if type(row.get('score')) is int and row['score'] >= 0 else {'qualify_level_no': None, 'stars_display': None}
            ranks.append({'camp': camp, 'rank_type': int(rank_type), 'rank': index+1,
                          'avatar_id': avatar_id, 'nickname': nickname,
                          'score_raw': row.get('score'), **conversion,
                          'score_note': 'Converted using recovered camp rank table and the client rank_score_2_no_star formula.',
                          'source': 'client_cache_snapshot'})
    totals = overall_stats(seasons, roles)
    for rank in ranks:
        rank['overall_ranked_stats'] = next((s for s in totals if s['avatar_id'] == rank['avatar_id'] and s['camp'] == rank['camp']), None)
    return {'captured_at_unix': source.get('captured_at_unix'),
            'requested_scope': {'hunter_top': 100, 'survivor_top': 100,
                                'win_rate': '(wins + ties) / games',
                                'period': 'all returned ranked seasons, same camp'},
            'mode': 'fright_night_2v8_ranked', 'confirmed_match_type': 1347,
            'players': players, 'leaderboard_cache_rows': ranks,
            'player_season_stats': seasons, 'role_usage': roles,
            'player_overall_ranked_stats': totals,
            'ranked_battle_index': battles, 'checks': checks,
            'limitations': ['Cached profiles and leaderboard rows are incomplete snapshots.',
                            'Roles have usage counts, but per-role win rates are not available from these aggregates.',
                            'No match detail has been fetched by this offline exporter.',
                            'Role usage in older seasons may be incomplete; shares of all games are null unless coverage reconciles.',
                            'Only the confirmed ranked type 1347 is selected; warm variants are not assumed.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = export_cache(json.loads(args.source.read_text('utf-8')))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: len(result[k]) for k in ['players', 'leaderboard_cache_rows', 'player_season_stats', 'role_usage', 'ranked_battle_index', 'checks']}))


if __name__ == '__main__':
    main()
