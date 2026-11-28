"""Requested leaderboard statistics, based only on returned ranked match samples."""
import argparse
import collections
import datetime
import json
from pathlib import Path

from export_client_cache import export_cache
from normalize_battle_sample import normalize_battles

ROOT = Path(__file__).resolve().parent
CST = datetime.timezone(datetime.timedelta(hours=8))


def summarize_player(avatar_id, expected_ids, raw_battles, role_names):
    expected = set(expected_ids)
    selected = {bid: raw_battles[bid] for bid in expected if bid in raw_battles}
    normalized = normalize_battles(selected, role_names, [avatar_id])
    records = [r for r in normalized['battle_players'] if r['avatar_id'] == avatar_id]
    metadata = {r['battle_id']: r for r in normalized['battles']}

    def stats(rows):
        outcomes = collections.Counter(r['outcome'] for r in rows)
        games = len(rows)
        timestamps = [metadata[r['battle_id']]['game_start_time'] for r in rows
                      if isinstance(metadata[r['battle_id']]['game_start_time'], int)]
        groups = collections.Counter((r['camp'], r['hero_id'], r['hero_name']) for r in rows)
        labels = {(r['camp'], r['hero_id']): r for r in rows}
        ai_roles = collections.Counter((r['camp'], r['hero_id']) for r in rows if r['battle_has_ai'] is True)
        no_ai_roles = collections.Counter((r['camp'], r['hero_id']) for r in rows if r['battle_has_ai'] is False)
        return {'games': games, 'wins': outcomes['win'], 'ties': outcomes['tie'],
                'losses': outcomes['loss'],
                'win_rate': (outcomes['win'] + outcomes['tie']) / games if games else None,
                'win_rate_definition': '(wins + ties) / games',
                'games_with_ai': sum(r['battle_has_ai'] is True for r in rows),
                'games_without_ai_mark': sum(r['battle_has_ai'] is False for r in rows),
                'games_with_unknown_ai_mark': sum(r['battle_has_ai'] is None for r in rows),
                'first_battle_time': datetime.datetime.fromtimestamp(min(timestamps), CST).isoformat() if timestamps else None,
                'last_battle_time': datetime.datetime.fromtimestamp(max(timestamps), CST).isoformat() if timestamps else None,
                'role_usage': [{'camp': camp, 'hero_id': hero, 'hero_name': name, 'uses': count,
                                'hero_person_name': labels[(camp, hero)].get('hero_person_name'),
                                'hero_display_name': labels[(camp, hero)].get('hero_display_name'),
                                'uses_with_ai': ai_roles[(camp, hero)],
                                'uses_without_ai_mark': no_ai_roles[(camp, hero)],
                                'uses_with_unknown_ai_mark': count - ai_roles[(camp, hero)] - no_ai_roles[(camp, hero)],
                                'usage_share': count / games}
                               for (camp, hero, name), count in groups.most_common()]}

    all_stats = stats(records)
    return {'avatar_id': avatar_id, 'scope': 'all returned and valid ranked match samples, not lifetime totals',
            'returned_ranked_ids': len(expected), 'valid_ranked_games': len(records),
            'missing_detail_count': len(expected - set(raw_battles)),
            'unusable_or_missing_player_count': len(selected) - len(records),
            'sample_complete_for_returned_ids': len(records) == len(expected),
            'overall': all_stats,
            'by_camp': {camp: stats([r for r in records if r['camp'] == camp])
                        for camp in ('hunter', 'survivor')}}


def build_progress(cache, raw_battles, role_names):
    exported = export_cache(cache, role_names)
    ranks = [r for r in exported['leaderboard_cache_rows'] if r['rank'] <= 100]
    profiles = cache['caches']['personal_cache_helper']['_cache_data']
    result = []
    for rank in ranks:
        avatar = rank['avatar_id']
        history = profiles.get(avatar, {}).get('paiduihuigu_battle_ids', {}).get('avatar_info')
        row = {k: rank[k] for k in ('camp', 'rank', 'rank_type', 'avatar_id', 'nickname', 'score_raw', 'stars_display')}
        if not isinstance(history, dict):
            row.update({'status': 'history_not_loaded', 'sample_stats': None})
        else:
            ids, modes = history.get('battle_history_list', []), history.get('battle_type_list', [])
            if len(ids) != len(modes):
                row.update({'status': 'history_id_mode_length_mismatch', 'sample_stats': None})
            else:
                selected = [bid for bid, mode in zip(ids, modes) if mode == 1347]
                summary = summarize_player(avatar, selected, raw_battles, role_names)
                status = 'no_ranked_games_in_returned_history' if not selected else (
                    'complete_for_returned_history' if summary['sample_complete_for_returned_ids'] else 'partial_details')
                row.update({'status': status, 'sample_stats': summary,
                            'same_camp_stats': summary['by_camp'][rank['camp']]})
        result.append(row)
    return {'target': {'hunter_top': 100, 'survivor_top': 100,
                       'win_rate': '(wins + ties) / games',
                       'sample_scope': 'all ranked games returned by each player profile history'},
            'captured_at_unix': cache.get('captured_at_unix'), 'rows': result,
            'coverage': {camp: {'loaded_rank_rows': sum(r['camp'] == camp for r in result),
                                'rows_with_complete_returned_history': sum(
                                    r['camp'] == camp and r['status'] == 'complete_for_returned_history' for r in result)}
                         for camp in ('hunter', 'survivor')},
            'complete': all(sum(r['camp'] == camp and r['status'] == 'complete_for_returned_history'
                                for r in result) == 100 for camp in ('hunter', 'survivor')),
            'limitations': ['A missing history or failed detail is not a loss or zero win rate.',
                            'The number of visible matches is limited by the game; no lifetime estimate is made.',
                            'Only confirmed ranked mode 1347 is selected; other mode variants require validation.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--battle-details', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    cache = json.loads(args.cache.read_text('utf-8'))
    battles = json.loads(args.battle_details.read_text('utf-8'))
    names = json.loads((ROOT / 'data/role_names.json').read_text('utf-8'))
    result = build_progress(cache, battles, names)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'coverage': result['coverage'], 'complete': result['complete']}))


if __name__ == '__main__':
    main()
