"""Read-only comparison of one role under nested daily leaderboard cutoffs."""
import argparse
import collections
import hashlib
import json
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from daily_roster_audit import audit_roster
from normalize_battle_sample import normalize_battles

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / 'server'))
from import_snapshot import prepare


def percent(numerator, denominator):
    if not denominator:
        return None
    return str((Decimal(numerator) * 100 / Decimal(denominator)).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def analyze(directory, hero_id=5, cutoffs=(300, 100, 50)):
    directory = Path(directory)
    list_path, detail_path = directory / 'rank_lists.json', directory / 'rank_battles.json'
    lists = json.loads(list_path.read_bytes())
    details = json.loads(detail_path.read_bytes())
    roster_audit = audit_roster(lists)
    if details.get('phase') != 'details_complete' or lists['run_id'] != details.get('run_id'):
        raise ValueError('Roster and completed details must belong to one batch')
    if any(type(n) is not int or not 1 <= n <= lists['top_each'] for n in cutoffs) or len(set(cutoffs)) != len(cutoffs):
        raise ValueError('Cutoffs must be distinct valid daily ranks')
    raw = details['battles']
    name_path = ROOT / 'collector/data/role_names.json'
    names = json.loads(name_path.read_bytes())
    target_name = names['OGC2_DENFENDER_CHAR_FULLNAME' + str(hero_id)] + '（' + names['OGC2_DENFENDER_CHAR_NAME' + str(hero_id)] + '）'
    normalized = normalize_battles(raw, names, {a for battle in raw.values() for a in battle['player_info']})
    if normalized['checks']:
        raise ValueError('Original participant normalization checks are not clean')
    by_match = collections.defaultdict(list)
    for row in normalized['battle_players']:
        by_match[row['battle_id']].append(row)
    match_metadata = {row['battle_id']: row for row in normalized['battles']}
    effective, exclusion = set(), {}
    for bid, match in match_metadata.items():
        people = by_match[bid]
        if match['match_type'] != 1347 or match['original_match_type'] != 1347:
            exclusion[bid] = 'other_actual_or_original_mode'
        elif (match['players_returned'] != 10 or
              collections.Counter(p['camp'] for p in people) != {'hunter': 2, 'survivor': 8}):
            exclusion[bid] = 'incomplete_match'
        elif any(p['battle_has_ai'] is not False or p['is_ai'] != 0 or
                 p['ai_player_count'] != 0 or p['unknown_ai_player_count'] != 0 for p in people):
            exclusion[bid] = 'ai_or_unknown'
        elif any(p['role_audit_status'] != 'fields_agree' for p in people):
            raise ValueError('Role audit is incomplete for an otherwise effective match')
        else:
            effective.add(bid)
    tiers, match_sets, own_match_sets, own_records = [], {}, {}, {}
    for top in cutoffs:
        ids = {camp: {row.get('key') or row['avatar_info']['eid'] for row in lists['ranks'][rank_type]
                      if row['rank'] <= top} for camp, rank_type in [('hunter', '158'), ('survivor', '157')]}
        public = {camp: {avatar for avatar in members if lists['players'][avatar]['history_status'] == 'loaded'}
                  for camp, members in ids.items()}
        for members in ids.values():
            for avatar in members:
                player = lists['players'][avatar]
                if player['history_status'] != 'loaded' and player.get('reply_errcode') != 405:
                    raise ValueError('Nonpublic player status must be an explicit private response')
        selected_ids = ids['hunter'] | ids['survivor']
        public_ids = public['hunter'] | public['survivor']
        history = {avatar: set(lists['players'][avatar]['ranked_battle_ids']) for avatar in public_ids}
        query_ids = set().union(*history.values()) if history else set()
        if not query_ids.issubset(raw):
            raise ValueError('Some selected public history details are missing')
        selected_matches = query_ids & effective
        for avatar, bids in history.items():
            if any(avatar not in raw[bid]['player_info'] for bid in bids):
                raise ValueError('A profile history contains an unrelated match')
        hunter_people = [person for bid in selected_matches for person in by_match[bid] if person['camp'] == 'hunter']
        role_picks = sum(person['hero_id'] == hero_id for person in hunter_people)
        # Only the selected hunter leaderboard player's own returned history,
        # own identity and hunter camp qualify in the alternative scope.
        own = {(bid, avatar): person for avatar in public['hunter'] for bid in history[avatar] & effective
               for person in by_match[bid] if person['avatar_id'] == avatar and person['camp'] == 'hunter'}
        own_matches = {bid for bid, _ in own}
        own_players = {avatar for _, avatar in own}
        own_picks = sum(person['hero_id'] == hero_id for person in own.values())
        coverage = {
            camp: {'board_players': len(ids[camp]), 'public_players': len(public[camp]),
                   'private_405_players': len(ids[camp] - public[camp]),
                   'public_coverage_percent': percent(len(public[camp]), len(ids[camp])),
                   'public_with_any_effective_returned_match': sum(bool(history[a] & effective) for a in public[camp])}
            for camp in ('hunter', 'survivor')}
        tiers.append({
            'top_each': top,
            'coverage': {
                'board_slots': top * 2, 'unique_board_players': len(selected_ids),
                'public_unique_players': len(public_ids),
                'private_405_unique_players': len(selected_ids - public_ids),
                'public_unique_coverage_percent': percent(len(public_ids), len(selected_ids)),
                'by_camp': coverage,
            },
            'all_participants': {
                'queried_unique_matches': len(query_ids), 'effective_matches': len(selected_matches),
                'excluded_matches': dict(collections.Counter(exclusion[bid] for bid in query_ids - effective)),
                'role_picks': role_picks, 'hunter_picks': len(hunter_people),
                'pick_rate_percent': percent(role_picks, len(hunter_people)),
                'effective_match_ids': sorted(selected_matches),
            },
            'hunter_board_own_camp': {
                'public_players': len(public['hunter']), 'players_with_eligible_hunter_samples': len(own_players),
                'eligible_player_coverage_percent': percent(len(own_players), top),
                'eligible_among_public_percent': percent(len(own_players), len(public['hunter'])),
                'effective_matches': len(own_matches), 'role_picks': own_picks, 'hunter_picks': len(own),
                'pick_rate_percent': percent(own_picks, len(own)),
                'effective_match_ids': sorted(own_matches),
            },
        })
        match_sets[top], own_match_sets[top], own_records[top] = selected_matches, own_matches, set(own)
    comparisons = []
    ordered = sorted(cutoffs)
    for i, smaller in enumerate(ordered):
        for larger in ordered[i + 1:]:
            row = {'smaller_top_each': smaller, 'larger_top_each': larger}
            for label, sets in [('all_participants_matches', match_sets), ('hunter_board_own_camp_matches', own_match_sets),
                                ('hunter_board_own_camp_records', own_records)]:
                a, b = sets[smaller], sets[larger]
                if a - b:
                    raise ValueError('Nested leaderboard cutoff unexpectedly has nonnested samples')
                row[label] = {'smaller_count': len(a), 'larger_count': len(b), 'intersection': len(a & b),
                              'smaller_only': len(a - b), 'larger_only': len(b - a),
                              'jaccard_percent': percent(len(a & b), len(a | b))}
            comparisons.append(row)
    result = {
        'schema_version': 1, 'run_id': lists['run_id'], 'snapshot_date': roster_audit['collection_date'],
        'role': {'camp': 'hunter', 'hero_id': hero_id, 'name': target_name},
        'source': {'rank_lists_file': list_path.name, 'rank_lists_sha256': digest(list_path),
                   'rank_battles_file': detail_path.name, 'rank_battles_sha256': digest(detail_path),
                   'role_names_sha256': digest(name_path), 'daily_roster_passed': roster_audit['passed']},
        'definitions': {
            'all_participants': '两榜各前N的公开玩家各自ranked_battle_ids取并集，重新去重并筛选有效对局，统计所有追捕参赛者；雷蒙德人次/追捕总人次。',
            'hunter_board_own_camp': '只取追捕榜前N公开玩家本人主页返回且本人使用追捕阵营的有效记录；(battle_id,avatar_id)去重，不计同局路人或他人主页补出的记录。',
            'valid_match': '实际和原始模式均1347，完整2追捕8逃生，角色和身份核对一致，结果一致，剔除AI及未知标志。',
            'public_coverage': 'history_status=loaded的公开玩家数/所选榜单玩家数；不将私密玩家视为零出场。',
            'date': '使用snapshot_date当天同一采集批次最近返回的历史战绩；不是只筛当天发生的对局。',
        },
        'strata': tiers, 'sample_intersections': comparisons,
        'limitations': [
            '各排名范围的公开比例和有效样本量不同；未公开玩家无法观测，不作零值或加权补足。',
            '全员口径包含所选玩家遇到的路人，不等同于只统计榜前玩家自己。',
            '各范围是嵌套且共享对局，不能视为独立样本；也不是所有比赛的随机抽样。',
            '出场率是样本中的角色选择频率，不能据此推断强度、胜率或排名变化的因果关系。',
        ],
    }
    official_path = directory / '全员发布原始汇总.json'
    if official_path.exists() and lists['top_each'] in match_sets:
        official = json.loads(official_path.read_bytes())
        _, battles, records, _ = prepare(official)
        top = next(row for row in tiers if row['top_each'] == lists['top_each'])['all_participants']
        hunters = [r for r in records if r[2] == 'hunter']
        if (official['run_id'] != lists['run_id'] or set(battles) != match_sets[lists['top_each']] or
                len(hunters) != top['hunter_picks'] or sum(r[3] == hero_id for r in hunters) != top['role_picks']):
            raise ValueError('Full cutoff does not reconcile with the official publication sample')
        result['official_sample_crosscheck'] = {'passed': True, 'source_sha256': digest(official_path)}
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--hero-id', type=int, default=5)
    parser.add_argument('--cutoffs', nargs='+', type=int, default=[300, 100, 50])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = analyze(args.directory, args.hero_id, tuple(args.cutoffs))
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'run_id': result['run_id'], 'strata': [
        {'top_each': r['top_each'], 'coverage': r['coverage'],
         **{scope: {k: v for k, v in r[scope].items() if k != 'effective_match_ids'}
            for scope in ('all_participants', 'hunter_board_own_camp')}} for r in result['strata']]}, ensure_ascii=True))
