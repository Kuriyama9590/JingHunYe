"""Equal-weight common-role votes from each board player's own public history."""
import collections
import hashlib
import json
import re
import sys
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

from daily_roster_audit import audit_roster
from normalize_battle_sample import normalize_battles

ROOT = Path(__file__).resolve().parent.parent
# User-confirmed nonplayable placeholder in the original game name table.
# Keep the original table intact and reject any effective record using it.
PLACEHOLDER_ROLES = frozenset((('survivor', 1),))
sys.path.append(str(ROOT / 'server'))
from import_snapshot import prepare


def _rounded(value):
    return str((Decimal(value.numerator) / Decimal(value.denominator)).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP))


def _catalog(names, camp):
    prefix = 'OGC2_DENFENDER_CHAR_' if camp == 'hunter' else 'OGC2_ATTACKER_CHAR_'
    heroes = sorted(int(match.group(1)) for key in names
                    if (match := re.fullmatch(prefix + r'NAME([1-9][0-9]*)', key)))
    result = {}
    for hero in heroes:
        if (camp, hero) in PLACEHOLDER_ROLES:
            continue
        person, job = names.get(prefix + 'FULLNAME' + str(hero)), names[prefix + 'NAME' + str(hero)]
        if not person or not job:
            raise ValueError('Missing original role person/profession name')
        result[hero] = person + '（' + job + '）'
    return result


def _summarize_side(camp, rows, profiles, by_match, effective, catalog, minimum_matches):
    votes, supporting = {hero: Fraction(0) for hero in catalog}, collections.Counter()
    participants, own_records, own_matches, eligible_records, eligible_matches = [], set(), set(), set(), set()
    public, private, eligible, zero, low, tied = 0, 0, 0, 0, 0, 0
    for rank_row in sorted(rows, key=lambda r: r['rank']):
        avatar = rank_row.get('key') or rank_row['avatar_info']['eid']
        profile = profiles[avatar]
        person = {'rank': rank_row['rank'], 'avatar_id': avatar, 'history_status': profile.get('history_status'),
                  'eligible': False, 'effective_matches': 0, 'effective_battle_ids': [], 'hero_counts': [],
                  'most_used_hero_ids': [], 'vote_per_most_used_role': {'numerator': 0, 'denominator': 1}}
        if profile.get('history_status') != 'loaded':
            if profile.get('reply_errcode') != 405:
                raise ValueError('A board player has unresolved or unknown public-history status')
            private += 1
            person['exclusion_reason'] = 'private_405'
            participants.append(person)
            continue
        public += 1
        counts, bids = collections.Counter(), set()
        history_ids = set(profile.get('ranked_battle_ids', []))
        for bid in history_ids:
            if bid not in by_match or avatar not in by_match[bid]:
                raise ValueError('Returned personal match is absent or belongs to another player')
            row = by_match[bid][avatar]
            if bid in effective and row['camp'] == camp:
                if (camp, row['hero_id']) in PLACEHOLDER_ROLES:
                    raise ValueError('Effective record uses nonplayable placeholder role: survivor:1')
                if row['hero_id'] not in catalog:
                    raise ValueError('A personal role is not in the verified original catalog')
                counts[row['hero_id']] += 1
                bids.add(bid)
                own_records.add((bid, avatar))
                own_matches.add(bid)
        sample = sum(counts.values())
        leaders = sorted(hero for hero, count in counts.items() if count == max(counts.values())) if counts else []
        person.update(effective_matches=sample, effective_battle_ids=sorted(bids),
                      hero_counts=[{'hero_id': h, 'name': catalog[h], 'matches': n} for h, n in sorted(counts.items())],
                      most_used_hero_ids=leaders)
        if sample < minimum_matches:
            zero += sample == 0
            low += 0 < sample < minimum_matches
            person['exclusion_reason'] = 'no_effective_same_camp_matches' if sample == 0 else 'below_minimum_matches'
        else:
            eligible += 1
            tied += len(leaders) > 1
            share = Fraction(1, len(leaders))
            person.update(eligible=True, exclusion_reason=None,
                          vote_per_most_used_role={'numerator': share.numerator, 'denominator': share.denominator})
            for hero in leaders:
                votes[hero] += share
                supporting[hero] += 1
            eligible_records.update((bid, avatar) for bid in bids)
            eligible_matches.update(bids)
        participants.append(person)
    if public + private != len(rows) or public != eligible + zero + low or sum(votes.values(), Fraction(0)) != eligible:
        raise ValueError('Preference player classes or exact total votes do not reconcile')
    roles, previous, rank = [], None, None
    for position, hero in enumerate(sorted(catalog, key=lambda h: (-votes[h], h)), 1):
        exact = votes[hero]
        if exact != previous:
            rank = position
        roles.append({'rank': rank if eligible else None, 'hero_id': hero, 'name': catalog[hero],
                      'exact_votes': {'numerator': exact.numerator, 'denominator': exact.denominator},
                      'display_votes': _rounded(exact),
                      'vote_rate_percent': _rounded(exact * 100 / eligible) if eligible else None,
                      'supporting_players': supporting[hero]})
        previous = exact
    return {
        'camp': camp, 'board_players': len(rows), 'public_players': public, 'private_players': private,
        'eligible_players': eligible, 'insufficient_players': zero + low,
        'zero_effective_players': zero, 'low_sample_players': low,
        'players_with_at_least_one_valid_match': public - zero,
        'public_coverage_percent': _rounded(Fraction(public * 100, len(rows))),
        'eligible_coverage_percent': _rounded(Fraction(eligible * 100, len(rows))),
        'eligible_among_public_percent': _rounded(Fraction(eligible * 100, public)) if public else None,
        'own_effective_picks': len(own_records), 'unique_effective_matches': len(own_matches),
        'eligible_picks': len(eligible_records), 'eligible_unique_matches': len(eligible_matches),
        'total_votes': eligible, 'players_with_tied_most_used_roles': tied,
        'roles': roles, 'top_three': roles[:3] if eligible else [], 'participants': participants,
    }


def summarize_preferences(source_path, source_data, minimum_matches=5):
    """Rebuild both preference boards without game access or filesystem writes."""
    if type(minimum_matches) is not int or minimum_matches < 1:
        raise ValueError('minimum_matches must be a positive integer')
    source_path = Path(source_path).resolve()
    source_payload = source_path.read_bytes()
    if json.loads(source_payload) != source_data or source_data.get('stat_scope') != 'all_participants':
        raise ValueError('Preference source must match the supplied all-participant publication data')
    list_path, detail_path = source_path.parent / 'rank_lists.json', source_path.parent / 'rank_battles.json'
    names_path = ROOT / 'collector/data/role_names.json'
    list_payload, detail_payload, names_payload = [p.read_bytes() for p in (list_path, detail_path, names_path)]
    lists, details, names = [json.loads(payload) for payload in (list_payload, detail_payload, names_payload)]
    audit = audit_roster(lists)
    if (lists['run_id'] != source_data.get('run_id') or details.get('run_id') != lists['run_id'] or
            details.get('phase') != 'details_complete' or source_data.get('top_each') != lists['top_each']):
        raise ValueError('Preference roster, histories and completed details are from different batches')
    raw = details['battles']
    normalized = normalize_battles(raw, names, {a for battle in raw.values() for a in battle['player_info']})
    if normalized['checks']:
        raise ValueError('Preference original participant normalization checks are not clean')
    by_match = collections.defaultdict(dict)
    for row in normalized['battle_players']:
        by_match[row['battle_id']][row['avatar_id']] = row
    effective = set()
    for match in normalized['battles']:
        people = list(by_match[match['battle_id']].values())
        if (match['match_type'] != 1347 or match['original_match_type'] != 1347 or match['players_returned'] != 10 or
                collections.Counter(p['camp'] for p in people) != {'hunter': 2, 'survivor': 8} or
                any(p['battle_has_ai'] is not False or p['is_ai'] != 0 or p['ai_player_count'] != 0 or
                    p['unknown_ai_player_count'] != 0 for p in people)):
            continue
        if any(p['role_audit_status'] != 'fields_agree' for p in people):
            raise ValueError('Preference effective match has incomplete role audit')
        effective.add(match['battle_id'])
    # Reconcile the independently filtered original detail sample with the
    # publication source, including each person's role/camp/outcome, not just N.
    official_names, official_battles, official_records, _ = prepare(source_data)
    original_records = {(bid, p['avatar_id'], p['camp'], p['hero_id'], p['outcome'])
                        for bid in effective for p in by_match[bid].values()}
    if any((camp, hero) in PLACEHOLDER_ROLES for _, _, camp, hero, _ in original_records):
        raise ValueError('Effective record uses nonplayable placeholder role: survivor:1')
    if set(official_battles) != effective or set(official_records) != original_records:
        raise ValueError('Preference original effective sample differs from publication source')
    source_members = {(r['camp'], r['avatar_id']): (r['rank'], r.get('sample') is not None) for r in source_data['rows']}
    expected_members = {(camp, r.get('key') or r['avatar_info']['eid']):
                        (r['rank'], lists['players'][r.get('key') or r['avatar_info']['eid']].get('history_status') == 'loaded')
                        for kind, camp in [('158', 'hunter'), ('157', 'survivor')] for r in lists['ranks'][kind]}
    if source_members != expected_members:
        raise ValueError('Preference daily membership or public status differs from source')
    result = {
        'schema_version': 1, 'semantics_version': 'personal-common-role-v1', 'run_id': lists['run_id'],
        'snapshot_date': audit['collection_date'], 'minimum_matches': minimum_matches,
        'definitions': {
            'scope': '分别统计当天追捕榜和逃生榜前N名玩家本人公开主页返回的本阵营有效战绩，不补入他人主页发现的路人记录。',
            'eligibility': '至少minimum_matches场有效本人本阵营记录；未公开和样本不足者不投票，不补零。',
            'vote': '每位达标玩家合计1票，投给个人有效样本中出场最多的角色；k个角色并列最多时各获1/k票。',
            'rate': '角色精确票数 / 达标玩家人数；这是最近公开样本的常用角色票占比，不是逐局出场率。',
            'ranking': 'Fraction精确票数降序，同票并列并跳位，hero_id只决定并列展示顺序；显示两位小数。',
            'sample': '只使用该玩家自己的ranked_battle_ids；(battle_id,avatar_id)去重；模式1347、完整2追捕8逃生、无AI或未知标志、角色与结果核验一致。',
        },
        'source_provenance': {
            'source_file': source_path.name, 'source_sha256': hashlib.sha256(source_payload).hexdigest(),
            'rank_lists_file': list_path.name, 'rank_lists_sha256': hashlib.sha256(list_payload).hexdigest(),
            'rank_battles_file': detail_path.name, 'rank_battles_sha256': hashlib.sha256(detail_payload).hexdigest(),
            'role_names_sha256': hashlib.sha256(names_payload).hexdigest(), 'daily_roster_passed': audit['passed'],
            'effective_matches_verified': len(effective), 'effective_participants_verified': len(original_records),
        },
        'limitations': ['榜前玩家公开程度和有效场数不同；不能代表未公开玩家、赛季全部选择或全服偏好。',
                       '最低场数是栏目规则，不保证每个人偏好已稳定；0票仅表示本期达标样本中没有获得最多角色票。'],
    }
    for kind, camp in [('158', 'hunter'), ('157', 'survivor')]:
        catalog = _catalog(names, camp)
        if any(c == camp and catalog.get(hero) != name for (c, hero), name in official_names.items()):
            raise ValueError('Preference role ID/name mapping differs from original catalog')
        result[camp] = _summarize_side(camp, lists['ranks'][kind], lists['players'], by_match, effective, catalog, minimum_matches)
    return result
