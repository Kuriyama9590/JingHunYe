"""Review-only, equally weighted preferences of public hunter board players."""
import argparse
import collections
import hashlib
import json
import re
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

from daily_roster_audit import audit_roster
from normalize_battle_sample import normalize_battles

ROOT = Path(__file__).resolve().parent.parent


def rounded(value):
    return str((Decimal(value.numerator) / Decimal(value.denominator)).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP))


def role_catalog(names):
    ids = sorted(int(match.group(1)) for key in names
                 if (match := re.fullmatch(r'OGC2_DENFENDER_CHAR_NAME([1-9][0-9]*)', key)))
    catalog = {}
    for hero in ids:
        job = names['OGC2_DENFENDER_CHAR_NAME' + str(hero)]
        person = names.get('OGC2_DENFENDER_CHAR_FULLNAME' + str(hero))
        if not person or not job:
            raise ValueError('Hunter role requires both official person and profession names')
        catalog[hero] = {'hero_id': hero, 'person_name': person, 'profession_name': job,
                         'name': person + '（' + job + '）'}
    return catalog


def summarize_votes(player_counts, catalog, minimum_samples=5):
    """One vote per eligible person; exact fractional allocation on top ties."""
    if type(minimum_samples) is not int or minimum_samples < 1:
        raise ValueError('Minimum samples must be a positive integer')
    votes = {hero: Fraction(0) for hero in catalog}
    support, eligible, tied, eligible_picks = collections.Counter(), 0, 0, 0
    allocations = []
    for avatar, counts in sorted(player_counts.items()):
        if any(hero not in catalog or type(n) is not int or n < 0 for hero, n in counts.items()):
            raise ValueError('Unknown hunter role or invalid per-player count')
        sample = sum(counts.values())
        if sample < minimum_samples:
            continue
        leaders = sorted(hero for hero, count in counts.items() if count == max(counts.values()))
        share = Fraction(1, len(leaders))
        eligible += 1
        eligible_picks += sample
        tied += len(leaders) > 1
        for hero in leaders:
            votes[hero] += share
            support[hero] += 1
        allocations.append({'avatar_id': avatar, 'effective_hunter_samples': sample,
                            'most_used_hero_ids': leaders, 'most_used_count': counts[leaders[0]],
                            'vote_per_tied_role_numerator': share.numerator,
                            'vote_per_tied_role_denominator': share.denominator})
    if sum(votes.values(), Fraction(0)) != eligible:
        raise ValueError('Preference votes do not reconcile with eligible players')
    rows, previous, rank = [], None, None
    for position, hero in enumerate(sorted(catalog, key=lambda h: (-votes[h], h)), 1):
        exact = votes[hero]
        if exact != previous:
            rank = position
        rows.append({**catalog[hero], 'rank': rank if eligible else None,
                     'votes_numerator': exact.numerator, 'votes_denominator': exact.denominator,
                     'votes_exact': str(exact), 'votes_display': rounded(exact),
                     'vote_share_percent': rounded(exact * 100 / eligible) if eligible else None,
                     'supporting_players': support[hero]})
        previous = exact
    return {'minimum_effective_samples': minimum_samples, 'eligible_players': eligible,
            'eligible_effective_hunter_picks': eligible_picks, 'total_votes': eligible,
            'players_with_tied_most_used_roles': tied, 'roles': rows, 'top_three': rows[:3] if eligible else [],
            'player_vote_allocations': allocations}


def summarize_hunter_preferences(lists, details, names, top=300, minimum_samples=5):
    """Pure analysis from this batch's rosters and original compact details."""
    if (lists.get('phase') != 'lists_complete' or details.get('phase') != 'details_complete' or
            not lists.get('run_id') or lists['run_id'] != details.get('run_id')):
        raise ValueError('Complete roster and details must belong to one batch')
    if type(top) is not int or not 1 <= top <= lists['top_each']:
        raise ValueError('Invalid leaderboard cutoff')
    ranks = [r for r in lists['ranks']['158'] if r['rank'] <= top]
    if sorted(r['rank'] for r in ranks) != list(range(1, top + 1)):
        raise ValueError('Selected hunter leaderboard ranks are incomplete')
    roster = {r.get('key') or r['avatar_info']['eid']: r['rank'] for r in ranks}
    if len(roster) != top:
        raise ValueError('Selected hunter leaderboard identities are duplicated')
    public, private = set(), set()
    for avatar in roster:
        profile = lists['players'][avatar]
        if profile.get('history_status') == 'loaded':
            public.add(avatar)
        elif profile.get('reply_errcode') == 405:
            private.add(avatar)
        else:
            raise ValueError('Unfinished or unknown profile status')
    raw = details['battles']
    normalized = normalize_battles(raw, names, {a for b in raw.values() for a in b['player_info']})
    if normalized['checks']:
        raise ValueError('Participant normalization checks are not clean')
    by_match = collections.defaultdict(dict)
    for row in normalized['battle_players']:
        by_match[row['battle_id']][row['avatar_id']] = row
    valid = set()
    for battle in normalized['battles']:
        bid, people = battle['battle_id'], list(by_match[battle['battle_id']].values())
        if (battle['match_type'] != 1347 or battle['original_match_type'] != 1347 or
                battle['players_returned'] != 10 or
                collections.Counter(p['camp'] for p in people) != {'hunter': 2, 'survivor': 8} or
                any(p['battle_has_ai'] is not False or p['is_ai'] != 0 or p['ai_player_count'] != 0 or
                    p['unknown_ai_player_count'] != 0 for p in people)):
            continue
        if any(p['role_audit_status'] != 'fields_agree' for p in people):
            raise ValueError('Effective match role audit is not verified')
        valid.add(bid)
    counts = {avatar: collections.Counter() for avatar in public}
    own_records, own_matches = set(), set()
    for avatar in public:
        history_ids = set(lists['players'][avatar]['ranked_battle_ids'])
        if not history_ids.issubset(raw):
            raise ValueError('Some returned public history details are missing')
        for bid in history_ids:
            if avatar not in by_match[bid]:
                raise ValueError('A profile history contains an unrelated match')
            person = by_match[bid][avatar]
            if bid in valid and person['camp'] == 'hunter':
                counts[avatar][person['hero_id']] += 1
                own_records.add((bid, avatar))
                own_matches.add(bid)
    catalog = role_catalog(names)
    main = summarize_votes(counts, catalog, minimum_samples)
    sensitivity = summarize_votes(counts, catalog, 1)
    histogram = collections.Counter(sum(c.values()) for c in counts.values())
    zero = histogram[0]
    below = sum(n for sample, n in histogram.items() if 0 < sample < minimum_samples)
    target = next((r for r in main['roles'] if r['hero_id'] == 5), None)
    return {
        'schema_version': 1, 'analysis_status': 'proposal_review_only', 'run_id': lists['run_id'],
        'top_hunter_rank': top, 'minimum_effective_samples': minimum_samples,
        'definitions': {
            'population': '当天追捕榜前N名；仅公开玩家本人主页返回、本人追捕阵营的有效记录。',
            'valid_match': '实际和原始模式均1347，完整2追捕8逃生；身份、角色和结果核验一致，剔除AI及未知标志。',
            'personal_sample': '(battle_id,avatar_id)去重，仅使用该玩家自己ranked_battle_ids；不补入他人主页发现的同局记录。',
            'vote': '至少达到指定有效场数的玩家每人1票，投给其个人样本出场最多角色；并列最多则1/k票精确平分。',
            'vote_share': '角色票数/达标玩家数；这是最近公开样本中的常用角色偏好，不是逐局出场率或全服偏好。',
            'ranking': '按Fraction精确票数降序，相同票数并列并跳位；展示两位小数，完整角色表包含0票角色。',
        },
        'coverage': {
            'board_players': top, 'public_players': len(public), 'private_405_players': len(private),
            'public_coverage_percent': rounded(Fraction(len(public) * 100, top)),
            'public_with_at_least_one_effective_hunter_sample': len(public) - zero,
            'public_without_effective_hunter_sample': zero,
            'public_with_positive_but_below_minimum_samples': below,
            'eligible_players': main['eligible_players'],
            'eligible_coverage_percent': rounded(Fraction(main['eligible_players'] * 100, top)),
            'eligible_among_public_percent': rounded(Fraction(main['eligible_players'] * 100, len(public))) if public else None,
            'effective_hunter_picks': len(own_records), 'unique_effective_matches': len(own_matches),
            'effective_sample_count_histogram': {str(k): v for k, v in sorted(histogram.items())},
        },
        'preference': main, 'minimum_one_sample_sensitivity': sensitivity, 'target_role_hero5': target,
        'limitations': ['未公开和样本不足者不投票，不作为零偏好。',
                       '最低场数为栏目规则，不是统计稳定性的保证；样本是个人最近返回记录，不是赛季全部对局。',
                       '每人等权避免样本多的玩家票更重；共同对局及社交队伍仍可能使选择相关。'],
    }


def analyze(directory, top=300, minimum_samples=5):
    directory = Path(directory)
    list_path, detail_path = directory / 'rank_lists.json', directory / 'rank_battles.json'
    name_path = ROOT / 'collector/data/role_names.json'
    lists, details, names = [json.loads(p.read_bytes()) for p in (list_path, detail_path, name_path)]
    audit = audit_roster(lists)
    result = summarize_hunter_preferences(lists, details, names, top, minimum_samples)
    result['snapshot_date'] = audit['collection_date']
    result['source'] = {name: {'file': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
                        for name, path in [('rank_lists', list_path), ('rank_battles', detail_path), ('role_names', name_path)]}
    result['source']['daily_roster_passed'] = audit['passed']
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--top', type=int, default=300)
    parser.add_argument('--minimum-samples', type=int, default=5)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = analyze(args.directory, args.top, args.minimum_samples)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'coverage': result['coverage'], 'roles': result['preference']['roles']}, ensure_ascii=True))
