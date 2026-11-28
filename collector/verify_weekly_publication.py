"""Independently reconcile a cumulative weekly publication to retained raw runs."""
import argparse
import collections
import datetime
import hashlib
import json
import zipfile
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

from daily_roster_audit import audit_roster
from verify_daily_publication import verify_metric_group

ROOT = Path(__file__).resolve().parent.parent
CST = datetime.timezone(datetime.timedelta(hours=8))
CAMPS = (('158', 'hunter'), ('157', 'survivor'))
MAP_NAMES = {5000110: '惊魂马戏团', 5000210: '惊魂火车站', 5000310: '惊魂码头', 5000410: '惊魂不夜楼'}
FIELDS = {
    'hunter': {'hit': ('hit_count', '次/人次', True),
               'knockdown': ('knockdown_count', '次/人次', True)},
    'survivor': {'charge': ('decryption_progress', '进度点/人次', True),
                 'kite': ('duration_restraint', '原始值/人次', False),
                 'rescue': ('rescue_count', '次/人次', True),
                 'control': ('add_stun_count', '次/人次', True)},
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def rounded(numerator, denominator=1, scale=1):
    return str((Decimal(numerator) * scale / Decimal(denominator)).quantize(
        Decimal('.01'), rounding=ROUND_HALF_UP))


def signature(battle):
    """Ignore mutable nicknames while binding all counted identities and results."""
    fields = ('hero_id', 'is_escaper', 'is_win', 'is_tie', 'is_ai')
    return (
        tuple(battle.get(key) for key in ('battle_id', 'match_type', 'original_match_type', 'game_start_time')),
        tuple(sorted((avatar, person.get('avatar_id'),
                      tuple(person.get('match_extra_info', {}).get(key) for key in fields))
                     for avatar, person in battle['player_info'].items())),
    )


def effective_people(bid, battle):
    """Reapply the complete human-only 2v8 policy directly to original rows."""
    require(battle.get('battle_id') == bid, 'Raw response key differs from battle identity')
    if battle.get('match_type') != 1347 or battle.get('original_match_type') != 1347:
        return None
    people = battle.get('player_info')
    if not isinstance(people, dict) or len(people) != 10:
        return None
    rows, counts, outcomes = {}, collections.Counter(), collections.defaultdict(set)
    for avatar, person in people.items():
        extra = person.get('match_extra_info', {})
        hero, escape, win, tie = [extra.get(key) for key in ('hero_id', 'is_escaper', 'is_win', 'is_tie')]
        if (person.get('avatar_id') != avatar or extra.get('g_avatar_id') not in (None, '', avatar) or
                type(hero) is not int or hero < 1 or extra.get('hero_id_by_battle_player') not in (None, hero) or
                any(value not in (0, 1) for value in (escape, win, tie)) or win + tie > 1 or
                extra.get('is_ai') != 0):
            return None
        camp = 'survivor' if escape else 'hunter'
        require((camp, hero) != ('survivor', 1), 'Effective record uses the nonplayable role placeholder')
        require(extra.get('g_avatar_id') == avatar and extra.get('hero_id_by_battle_player') == hero,
                'Effective compact participant/role audit is incomplete')
        outcome = 'tie' if tie else 'win' if win else 'loss'
        rows[avatar] = (camp, hero, outcome)
        counts[camp] += 1
        outcomes[camp].add(outcome)
    if counts != {'hunter': 2, 'survivor': 8}:
        return None
    if (outcomes['survivor'], outcomes['hunter']) not in (
            ({'win'}, {'loss'}), ({'loss'}, {'win'}), ({'tie'}, {'tie'})):
        return None
    return rows


def scan_sources(directories, receipts=None):
    """Read each source independently without loading any producer aggregation."""
    raw, own_histories, ever_public, sources, duplicate_rows = {}, collections.defaultdict(set), set(), [], 0
    original = [(Path(directory), read(Path(directory) / 'rank_lists.json'),
                 read(Path(directory) / 'rank_battles.json')) for directory in directories]
    original.sort(key=lambda item: item[2]['finished_at'])
    for directory, lists, details in original:
        audit_roster(lists)
        require(lists['run_id'] == details.get('run_id') == directory.name,
                'Original source run identities differ')
        require(details.get('phase') == 'details_complete', 'Original detail collection is incomplete')
        receipt = receipts[directory] if receipts is not None else {}
        missing = set(receipt.get('missing_battle_ids', []))
        if receipt:
            require(receipt['collection_date'] == datetime.datetime.fromtimestamp(details['finished_at'], CST).date().isoformat()
                    and receipt.get('missing_match_details', 0) == len(missing)
                    and (receipt['status'] == 'archived_with_missing_details') == bool(missing),
                    'Acceptance date, status or declared missing details differ')
        requested = set()
        for avatar, profile in lists['players'].items():
            if profile.get('history_status') == 'loaded':
                ever_public.add(avatar)
                personal_ids = set(profile.get('ranked_battle_ids', []))
                requested.update(personal_ids)
                own_histories[avatar].update(personal_ids)
                require(all(bid in missing or (bid in details['battles'] and avatar in details['battles'][bid]['player_info'])
                            for bid in personal_ids), 'Own homepage history has a missing or foreign match')
            else:
                require(profile.get('reply_errcode') == 405, 'Original history has an unresolved refusal')
        returned = set(details['battles'])
        require(returned <= requested and requested - returned == missing,
                'Original details differ from requested histories and the declared omissions')
        if receipt:
            require(len(requested) == receipt['requested_match_ids'] and len(returned) == receipt['raw_matches'],
                    'Requested or returned match count differs from the acceptance record')
        added = 0
        for bid, battle in details['battles'].items():
            if bid in raw:
                duplicate_rows += 1
                require(signature(raw[bid]) == signature(battle), 'Overlapping original match fields conflict')
            else:
                added += 1
            raw[bid] = battle
        sources.append({'directory': directory, 'lists': lists, 'details': details,
                        'added_unique_matches': added})
    sources.sort(key=lambda item: item['details']['finished_at'])
    effective = {bid: people for bid, battle in raw.items()
                 if (people := effective_people(bid, battle)) is not None}
    return {'raw': raw, 'effective': effective, 'sources': sources,
            'own_histories': own_histories, 'ever_public': ever_public,
            'duplicate_rows': duplicate_rows}


def historical_board_sample(scan):
    """Join each source's own board membership and personal returned match IDs."""
    keys = {'hunter': set(), 'survivor': set()}
    members = {'hunter': set(), 'survivor': set()}
    public_members = {'hunter': set(), 'survivor': set()}
    seen, batches, raw_rows = set(), [], 0
    for source in scan['sources']:
        lists = source['lists']
        batch_keys = set()
        for kind, camp in CAMPS:
            for row in lists['ranks'][kind]:
                avatar = row.get('key') or row['avatar_info']['eid']
                members[camp].add(avatar)
                profile = lists['players'][avatar]
                if profile.get('history_status') != 'loaded':
                    continue
                public_members[camp].add(avatar)
                for bid in set(profile.get('ranked_battle_ids', [])):
                    people = scan['effective'].get(bid)
                    if people is None:
                        continue
                    require(avatar in people, 'Historical board personal match has a foreign identity')
                    if people[avatar][0] == camp:
                        keys[camp].add((bid, avatar))
                        batch_keys.add((bid, avatar))
        raw_rows += len(batch_keys)
        batches.append({'run_id': lists['run_id'], 'effective_own_record_rows': len(batch_keys),
                        'added_unique_records': len(batch_keys - seen)})
        seen.update(batch_keys)
    return {'keys': keys, 'members': members, 'public_members': public_members,
            'raw_record_rows': raw_rows, 'batches': batches}


def metric_tallies(effective, retained, selected_keys):
    """Count only selected participant keys, preserving missing and null fields."""
    sample_counts = {camp: collections.Counter() for camp in FIELDS}
    totals = {camp: {key: collections.defaultdict(collections.Counter) for key in fields}
              for camp, fields in FIELDS.items()}
    for bid, avatar in selected_keys:
        require(bid in effective and avatar in effective[bid], 'Metric participant key is outside the effective sample')
        camp, hero, _ = effective[bid][avatar]
        sample_counts[camp][hero] += 1
        values = retained.get(bid, {}).get(avatar, {})
        for key, (field, _, _) in FIELDS[camp].items():
            tally = totals[camp][key][hero]
            if field not in values:
                tally['missing_picks'] += 1
            elif values[field] is None:
                tally['null_picks'] += 1
            else:
                require(type(values[field]) is int and values[field] >= 0, 'Metric value is not a nonnegative integer')
                tally['observed_picks'] += 1
                tally['total'] += values[field]
    return sample_counts, totals


def verify_metrics(scan, summary, names, map_ids=None):
    data, effective = summary['supplemental_statistics'], scan['effective']
    require(data['metric_semantics_version'] == 'full-response-per-pick-v3', 'Metric semantics differ')
    require(data['match_count'] == len(effective), 'Metric global sample differs')
    pairs = collections.Counter()
    for people in effective.values():
        hunters = []
        for camp, hero, _ in people.values():
            if camp == 'hunter':
                hunters.append(hero)
        pairs[tuple(sorted(hunters))] += 1
    expected_pairs, previous, rank = [], None, 0
    for position, (heroes, count) in enumerate(sorted(pairs.items(), key=lambda row: (-row[1], row[0])), 1):
        if count != previous:
            rank = position
        expected_pairs.append({'rank': rank, 'hero_ids': list(heroes),
                               'names': [names['hunter', hero] for hero in heroes],
                               'matches': count, 'match_rate_percent': rounded(count, len(effective), 100)})
        previous = count
    require(data['hunter_pairs']['sample_matches'] == len(effective) and
            data['hunter_pairs']['pairs'] == expected_pairs and
            data['hunter_pairs']['top_three'] == expected_pairs[:3], 'Independent hunter combinations differ')
    retained, archive_sources = {}, []
    metric_fields = {field for fields in FIELDS.values() for field, _, _ in fields.values()}
    for source in scan['sources']:
        directory, details = source['directory'], source['details']
        if not details.get('full_response_storage'):
            continue
        path = directory / 'rank_battles_full.jsonl'
        index, seen, lines = details['full_response_index'], set(), 0
        require(set(index) == set(details['battles']), 'Full-response original index is incomplete')
        with path.open('rb') as stream:
            for lines, line in enumerate(stream, 1):
                record = json.loads(line)
                bid = record.get('battle_id')
                require(record.get('run_id') == details['run_id'] and bid in index,
                        'Unexpected archived run or match')
                entry = index[bid]
                if lines != entry['record_index']:
                    continue
                require(hashlib.sha256(line).hexdigest() == entry['line_sha256'] and bid not in seen,
                        'Indexed original archive checksum or uniqueness differs')
                battle = record['battle']
                require(signature(battle) == signature(details['battles'][bid]),
                        'Full response and original compact identities differ')
                seen.add(bid)
                if bid not in effective:
                    continue
                if map_ids is not None:
                    ids = [area for area in battle['map_ids'] if area]
                    require(len(ids) == 1 and ids[0] in MAP_NAMES and map_ids.setdefault(bid, ids[0]) == ids[0],
                            'Original map ID is unknown, absent or inconsistent between batches')
                people = {}
                for avatar, person in battle['player_info'].items():
                    extra = person['match_extra_info']
                    require(person.get('avatar_id') == avatar and extra.get('g_avatar_id') == avatar and
                            extra.get('avatar_hero_id', {}).get(person.get('player_id')) == extra.get('hero_id'),
                            'Effective full response participant audit differs')
                    people[avatar] = {field: extra[field] for field in metric_fields if field in extra}
                require(bid not in retained or retained[bid] == people, 'Repeated full metric payload conflicts')
                retained[bid] = people
        require(seen == set(index) and lines == details['full_response_storage']['records'],
                'Original full archive coverage differs')
        archive_sources.append({'file': path.resolve().relative_to(ROOT).as_posix(),
                                'sha256': digest(path), 'indexed_matches': len(seen), 'retained_lines': lines})
    require(data['archive_provenance'] == archive_sources, 'Metric archive provenance differs')
    require(data['full_field_matches'] == len(retained) and
            data['basic_only_matches'] == len(effective) - len(retained) and
            data['full_field_coverage_percent'] == rounded(len(retained), len(effective), 100),
            'Independent full-field coverage differs')
    board_scope = 'board_usage' in summary
    if board_scope:
        require(all(data[camp + '_metrics'].get('scope') == 'historical_board_players_own_camp' for camp in FIELDS),
                'Performance metrics must use historical board members own records')
        sample = historical_board_sample(scan)
        selected_keys = set().union(*sample['keys'].values())
    else:
        selected_keys = {(bid, avatar) for bid, people in effective.items() for avatar in people}
    sample_counts, totals = metric_tallies(effective, retained, selected_keys)
    reports = {}
    minimum_picks = data.get('minimum_observed_picks', 1)
    require(type(minimum_picks) is int and minimum_picks >= 1, 'Invalid minimum for weekly performance awards')
    for camp, fields in FIELDS.items():
        group = data[camp + '_metrics']
        full_picks = sum(bid in retained for bid, avatar in selected_keys if effective[bid][avatar][0] == camp)
        require(group['full_field_picks'] == full_picks,
                'Full-field participant count differs')
        leaders, rows = verify_metric_group(group, camp, fields, sample_counts[camp], totals[camp], names, minimum_picks)
        reports[camp] = {'role_metric_rows_checked': rows, 'sample_picks': sum(sample_counts[camp].values()),
                         'full_field_picks': full_picks, 'leaders': leaders}
    return {'passed': True, 'full_field_matches': len(retained),
            'basic_only_matches': len(effective) - len(retained), 'sides': reports,
            **({'minimum_observed_picks': minimum_picks} if 'minimum_observed_picks' in data else {})}


def verify_preferences(scan, summary, role_names):
    data = summary['player_preferences']
    require(data['semantics_version'] == 'personal-common-role-weekly-cumulative-v1' and
            data['minimum_matches'] == 5, 'Weekly preference semantics differ')
    latest = scan['sources'][-1]['lists']
    reports = {}
    for kind, camp in CAMPS:
        prefix = 'OGC2_DENFENDER_CHAR_' if camp == 'hunter' else 'OGC2_ATTACKER_CHAR_'
        catalog = {int(key[len(prefix + 'NAME'):]): role_names[prefix + 'FULLNAME' + key[len(prefix + 'NAME'):]] + '（' + value + '）'
                   for key, value in role_names.items() if key.startswith(prefix + 'NAME') and
                   not (camp == 'survivor' and key == prefix + 'NAME1')}
        votes, supporters = {hero: Fraction(0) for hero in catalog}, collections.Counter()
        public = private = eligible = zero = low = tied = 0
        own_records, own_matches, eligible_records, eligible_matches = set(), set(), set(), set()
        expected_participants = []
        board = sorted(latest['ranks'][kind], key=lambda row: row['rank'])
        for rank_row in board:
            avatar = rank_row['key']
            loaded = avatar in scan['ever_public']
            counts, bids = collections.Counter(), set()
            if loaded:
                public += 1
                for bid in scan['own_histories'][avatar]:
                    if bid not in scan['effective']:
                        continue
                    person_camp, hero, _ = scan['effective'][bid][avatar]
                    if person_camp == camp:
                        require(hero in catalog, 'Personal effective role is absent from the original catalog')
                        counts[hero] += 1
                        bids.add(bid)
                        own_records.add((bid, avatar))
                        own_matches.add(bid)
            else:
                private += 1
            sample = sum(counts.values())
            leaders = sorted(hero for hero, count in counts.items() if count == max(counts.values())) if counts else []
            admitted, share = loaded and sample >= 5, Fraction(0)
            if admitted:
                eligible += 1
                tied += len(leaders) > 1
                share = Fraction(1, len(leaders))
                for hero in leaders:
                    votes[hero] += share
                    supporters[hero] += 1
                eligible_records.update((bid, avatar) for bid in bids)
                eligible_matches.update(bids)
                reason = None
            elif not loaded:
                reason = 'private_405'
            elif sample == 0:
                zero += 1
                reason = 'no_effective_same_camp_matches'
            else:
                low += 1
                reason = 'below_minimum_matches'
            expected_participants.append({'rank': rank_row['rank'], 'avatar_id': avatar,
                'history_status': 'loaded' if loaded else latest['players'][avatar]['history_status'],
                'eligible': admitted, 'effective_matches': sample, 'effective_battle_ids': sorted(bids),
                'hero_counts': [{'hero_id': hero, 'name': catalog[hero], 'matches': count} for hero, count in sorted(counts.items())],
                'most_used_hero_ids': leaders,
                'vote_per_most_used_role': {'numerator': share.numerator, 'denominator': share.denominator},
                'exclusion_reason': reason})
        require(sum(votes.values(), Fraction(0)) == eligible, 'One-vote-per-player conservation failed')
        roles, previous, rank = [], None, None
        for position, hero in enumerate(sorted(catalog, key=lambda key: (-votes[key], key)), 1):
            vote = votes[hero]
            if vote != previous:
                rank = position
            roles.append({'rank': rank if eligible else None, 'hero_id': hero, 'name': catalog[hero],
                          'exact_votes': {'numerator': vote.numerator, 'denominator': vote.denominator},
                          'display_votes': rounded(vote.numerator, vote.denominator),
                          'vote_rate_percent': rounded(vote.numerator, vote.denominator * eligible, 100) if eligible else None,
                          'supporting_players': supporters[hero]})
            previous = vote
        expected = {'camp': camp, 'board_players': len(board), 'public_players': public, 'private_players': private,
            'eligible_players': eligible, 'insufficient_players': zero + low, 'zero_effective_players': zero,
            'low_sample_players': low, 'players_with_at_least_one_valid_match': public - zero,
            'public_coverage_percent': rounded(public, len(board), 100),
            'eligible_coverage_percent': rounded(eligible, len(board), 100),
            'eligible_among_public_percent': rounded(eligible, public, 100) if public else None,
            'own_effective_picks': len(own_records), 'unique_effective_matches': len(own_matches),
            'eligible_picks': len(eligible_records), 'eligible_unique_matches': len(eligible_matches),
            'total_votes': eligible, 'players_with_tied_most_used_roles': tied,
            'roles': roles, 'top_three': roles[:3] if eligible else [], 'participants': expected_participants}
        for key, value in expected.items():
            require(data[camp].get(key) == value, 'Independent weekly preferences differ: ' + camp + '.' + key)
        reports[camp] = {key: expected[key] for key in ('board_players', 'public_players', 'private_players',
                                                       'eligible_players', 'total_votes', 'own_effective_picks')}
    return {'passed': True, 'sides': reports}


def verify_board_usage(scan, summary, role_names, publication):
    data = summary['board_usage']
    require(data['semantics_version'] == 'board-player-own-usage-v1' and
            data['run_id'] == summary['run_id'] and data['membership_scope'] == 'all_collected_boards' and
            data['deduplication_key'] == ['battle_id', 'avatar_id'], 'Historical board usage semantics differ')
    require('player_preferences' not in summary and 'minimum_matches' not in data,
            'Weekly usage must count all eligible records without the retired vote threshold')
    sample, reports = historical_board_sample(scan), {}
    all_keys = set().union(*sample['keys'].values())
    require(data['sample_picks'] == len(all_keys) and data['raw_record_rows'] == sample['raw_record_rows'] and
            data['duplicate_record_rows_removed'] == sample['raw_record_rows'] - len(all_keys) and
            data['unique_effective_matches'] == len({bid for bid, _ in all_keys}) and
            data['effective_players'] == len({avatar for _, avatar in all_keys}) and data['batches'] == sample['batches'],
            'Historical board usage global deduplication totals differ')
    archive = (ROOT / data['sample_records_file']).resolve()
    require(archive.is_relative_to(publication / '数据归档') and digest(archive) == data['sample_records_sha256'],
            'Historical board sample archive path or checksum differs')
    records = read(archive)
    expected_records = {(bid, avatar, *scan['effective'][bid][avatar]) for bid, avatar in all_keys}
    archived_records = {(row['battle_id'], row['avatar_id'], row['camp'], row['hero_id'], row['outcome'])
                        for row in records['records']}
    require(records['semantics_version'] == data['semantics_version'] and
            len(records['records']) == len(all_keys) and archived_records == expected_records,
            'Historical board sample archive identities, roles or outcomes differ')
    for _, camp in CAMPS:
        prefix = 'OGC2_DENFENDER_CHAR_' if camp == 'hunter' else 'OGC2_ATTACKER_CHAR_'
        catalog = {int(key[len(prefix + 'NAME'):]): role_names[prefix + 'FULLNAME' + key[len(prefix + 'NAME'):]] + '（' + value + '）'
                   for key, value in role_names.items() if key.startswith(prefix + 'NAME') and
                   not (camp == 'survivor' and key == prefix + 'NAME1')}
        per_player = {avatar: collections.Counter() for avatar in sample['members'][camp]}
        player_bids = {avatar: set() for avatar in sample['members'][camp]}
        counts, supporters = collections.Counter(), collections.defaultdict(set)
        for bid, avatar in sample['keys'][camp]:
            record_camp, hero, _ = scan['effective'][bid][avatar]
            require(record_camp == camp and hero in catalog, 'Historical board role mapping differs')
            per_player[avatar][hero] += 1
            player_bids[avatar].add(bid)
            counts[hero] += 1
            supporters[hero].add(avatar)
        total = sum(counts.values())
        roles, previous, rank = [], None, 0
        for position, (hero, picks) in enumerate(sorted(counts.items(), key=lambda row: (-row[1], row[0])), 1):
            if picks != previous:
                rank = position
            roles.append({'hero_id': hero, 'name': catalog[hero], 'picks': picks,
                          'usage_rate_percent': rounded(picks, total, 100), 'rank': rank,
                          'players_using_role': len(supporters[hero])})
            previous = picks
        participants = [
            {'avatar_id': avatar, 'picks': sum(per_player[avatar].values()),
             'effective_battle_ids': sorted(player_bids[avatar]),
             'hero_counts': [{'hero_id': hero, 'name': catalog[hero], 'picks': picks}
                             for hero, picks in sorted(per_player[avatar].items())]}
            for avatar in sorted(sample['members'][camp])
        ]
        players_with_samples = sum(bool(counter) for counter in per_player.values())
        expected = {'board_players': len(sample['members'][camp]),
                    'public_archive_players': len(sample['public_members'][camp]),
                    'no_public_archive_players': len(sample['members'][camp] - sample['public_members'][camp]),
                    'players_with_samples': players_with_samples,
                    'public_without_valid_samples': len(sample['public_members'][camp]) - players_with_samples,
                    'sample_picks': total, 'unique_effective_matches': len({bid for bid, _ in sample['keys'][camp]}),
                    'roles': roles, 'participants': participants,
                    'zero_sample_role_ids': sorted(set(catalog) - set(counts))}
        for key, value in expected.items():
            require(data[camp].get(key) == value, 'Independent historical board usage differs: ' + camp + '.' + key)
        reports[camp] = {key: expected[key] for key in ('board_players', 'public_archive_players',
                                                       'players_with_samples', 'sample_picks', 'unique_effective_matches')}
    return {'passed': True, 'membership_scope': 'all_collected_boards', 'sides': reports,
            'record_key': ['battle_id', 'avatar_id'], 'raw_record_rows': sample['raw_record_rows'],
            'sample_picks': len(all_keys), 'duplicate_record_rows_removed': sample['raw_record_rows'] - len(all_keys)}


def verify_coverage(scan, summary):
    latest = scan['sources'][-1]['lists']
    current = summary['current_collection_coverage']
    public = sum(profile.get('history_status') == 'loaded' for profile in latest['players'].values())
    require(current['run_id'] == latest['run_id'] and
            current['unique_players'] == len(latest['players']) and
            current['public_players'] == public and
            current['private_players'] == len(latest['players']) - public,
            'Current collection public coverage differs')
    if 'board_usage' in summary:
        historical = historical_board_sample(scan)
        camps = {camp: {'board_players': len(historical['members'][camp]),
                        'public_archive_players': len(historical['public_members'][camp]),
                        'no_public_archive_players': len(historical['members'][camp] - historical['public_members'][camp])}
                 for _, camp in CAMPS}
        for camp, expected in camps.items():
            require(all(summary['board_usage'][camp][key] == value for key, value in expected.items()),
                    'Historical board-camp archive coverage differs: ' + camp)
        return {'passed': True, 'current_public_players': public,
                'current_private_players': len(latest['players']) - public,
                'historical_board_camp_coverage': camps}
    cumulative = summary['cumulative_profile_coverage']
    public_archives = len(set(latest['players']) & scan['ever_public'])
    require(cumulative['roster_run_id'] == latest['run_id'] and
            cumulative['unique_players'] == len(latest['players']) and
            cumulative['public_archive_players'] == public_archives and
            cumulative['no_public_archive_players'] == len(latest['players']) - public_archives,
            'Cumulative public archive coverage differs')
    return {'passed': True, 'current_public_players': public,
            'current_private_players': len(latest['players']) - public,
            'cumulative_public_archive_players': public_archives,
            'cumulative_no_public_archive_players': len(latest['players']) - public_archives}


def single_sample(details, role_names):
    """Recount one collection for the dated briefing comparison."""
    effective = {bid: people for bid, battle in details['battles'].items()
                 if (people := effective_people(bid, battle)) is not None}
    counts = collections.Counter((camp, hero) for people in effective.values() for camp, hero, _ in people.values())
    sides = {}
    for _, camp in CAMPS:
        total = sum(count for (role_camp, _), count in counts.items() if role_camp == camp)
        roles, previous, rank = {}, None, 0
        prefix = 'OGC2_DENFENDER_CHAR_' if camp == 'hunter' else 'OGC2_ATTACKER_CHAR_'
        ordered = sorted(((hero, count) for (role_camp, hero), count in counts.items() if role_camp == camp),
                         key=lambda row: (-row[1], row[0]))
        for position, (hero, count) in enumerate(ordered, 1):
            if count != previous:
                rank = position
            job, person = role_names[prefix + 'NAME' + str(hero)], role_names[prefix + 'FULLNAME' + str(hero)]
            roles[hero] = {'name': person + '（' + job + '）' if person != job else job,
                           'picks': count, 'denominator': total, 'rate_percent': rounded(count, total, 100), 'rank': rank}
            previous = count
        sides[camp] = roles
    return len(effective), sides


def verify_rendered_art(poster, specification, actual, requested_box):
    """Bind the declared original artwork to its fitted pixels in the poster."""
    path = (ROOT / specification['file']).resolve()
    require(path.is_relative_to(ROOT) and digest(path) == specification['sha256'],
            'Briefing original visual path or checksum differs')
    require(actual['file'] == specification['file'] and actual['sha256'] == specification['sha256'] and
            actual.get('crop') == specification.get('crop') and actual.get('shape') == specification.get('shape'),
            'Briefing rendered visual provenance differs')
    with Image.open(path) as original:
        artwork = original.convert('RGBA')
    crop = specification.get('crop')
    if crop:
        require(len(crop) == 4 and 0 <= crop[0] < crop[2] <= artwork.width and
                0 <= crop[1] < crop[3] <= artwork.height, 'Briefing visual crop exceeds the original')
        artwork = artwork.crop(crop)
    shape = specification.get('shape')
    require(shape in (None, 'circle'), 'Unknown briefing visual mask')
    if shape == 'circle':
        mask = Image.new('L', artwork.size)
        ImageDraw.Draw(mask).ellipse((0, 0, artwork.width - 1, artwork.height - 1), fill=255)
        artwork.putalpha(ImageChops.multiply(artwork.getchannel('A'), mask))
    trim = artwork.getchannel('A').point(lambda value: 255 if value > 10 else 0).getbbox()
    require(trim is not None, 'Briefing visual is completely transparent')
    artwork = artwork.crop(trim)
    x, y, width, height = requested_box
    fitted = ImageOps.contain(artwork, (width, height), Image.Resampling.LANCZOS)
    left, top = x + (width - fitted.width) // 2, y + (height - fitted.height) // 2
    expected = [left, top, left + fitted.width, top + fitted.height]
    require(actual['box'] == expected and 64 <= left < expected[2] <= 900 and
            140 <= top < expected[3] <= 1216, 'Briefing visual placement differs or exceeds the safe area')
    opaque = fitted.getchannel('A').point(lambda value: 255 if value == 255 else 0)
    if opaque.getbbox():
        difference = ImageChops.difference(poster.crop(expected).convert('RGB'), fitted.convert('RGB'))
        require(ImageChops.multiply(difference, opaque.convert('RGB')).getbbox() is None,
                'Original visual opaque pixels are absent or altered in the delivered briefing')
    source_path = (ROOT / specification['provenance_file']).resolve() if specification.get('provenance_file') else path.with_suffix('.source.json')
    if source_path.exists():
        require(source_path.is_relative_to(ROOT), 'Briefing visual source record lies outside this project')
        if specification.get('source_sha256'):
            require(digest(source_path) == specification['source_sha256'], 'Briefing visual source evidence checksum differs')
        provenance = read(source_path)
        if provenance.get('files'):
            originals = {entry['file']: entry for entry in provenance['files']}
            require(path.name in originals and originals[path.name]['sha256'] == specification['sha256'],
                    'Official visual source record does not identify the displayed asset')
            for entry in originals.values():
                require(digest(source_path.parent / entry['file']) == entry['sha256'],
                        'Official visual source attachment checksum differs')
        elif provenance.get('asset'):
            require(provenance['asset'] == path.name and provenance['sha256'] == specification['sha256'],
                    'Generated visual source record does not identify the displayed asset')
    return {'file': specification['file'], 'sha256': specification['sha256'], 'shape': shape, 'box': expected,
            'opaque_pixels_verified': opaque.getbbox() is not None,
            'source_record_sha256': digest(source_path) if source_path.exists() else None}


def verify_illustrated_briefing(summary, publication, rendering, selected):
    briefing = summary['briefing']
    require(all(entry.get('layout_version') == 'illustrated-editorial-v2' for entry in rendering),
            'Mixed illustrated briefing layout versions')
    data, updates, personal = rendering
    require(data['subtitle'] == briefing['data_changes']['subtitle'] and
            data['sample_text'] == briefing['data_changes']['lines'][0], 'Illustrated briefing sample text differs')
    require(len(data['role_checks']) == len(selected) == 2, 'Illustrated briefing selected role coverage differs')
    catalog = read(ROOT / 'collector/data/poster_assets/avatars.json')
    assets, role_count = [], 0
    with Image.open(publication / summary['images'][1]['name']) as delivered:
        poster = delivered.convert('RGB')
    for position, (actual, change) in enumerate(zip(data['role_checks'], selected)):
        value = Decimal(change['change_pp'])
        arrow = '↑' if value > 0 else '↓' if value < 0 else '—'
        expected = {key: change[key] for key in ('camp', 'hero_id', 'change_pp',
                                                'previous_rate_percent', 'current_rate_percent')}
        expected.update(name=change['name'].split('（', 1)[0], direction=arrow,
                        displayed_change=f'{arrow} {abs(value):.2f}', bar_max_width=225)
        maximum = max(Decimal(change['previous_rate_percent']), Decimal(change['current_rate_percent']))
        expected['bar_lengths'] = [round(float(Decimal(change[key]) / maximum) * 225) if maximum else 0
                                   for key in ('previous_rate_percent', 'current_rate_percent')]
        require(all(actual.get(key) == value for key, value in expected.items()),
                'Illustrated briefing role, direction, amount or comparison bars differ')
        box = actual['change_box']
        require(64 <= box[0] < box[2] <= 900 and 140 <= box[1] < box[3] <= 1216,
                'Briefing change text exceeds the safe area')
        filename = catalog['roles'][f"{change['camp']}:{change['hero_id']}"]['icon']
        source = next(entry for entry in catalog['files'].values() if entry['file'] == filename)
        specification = {'file': 'collector/data/poster_assets/' + filename, 'sha256': source['png_sha256']}
        art_check = {**specification, 'crop': None, 'box': actual['portrait_box']}
        assets.append(verify_rendered_art(poster, specification, art_check, (79 + position * 414, 407, 127, 146)))
        role_count += 1
    source_updates = briefing['game_updates']
    fragments = [source_updates[key] for key in ('headline', 'release_date_label', 'release_status_label',
                                                'detail', 'source_label')]
    if source_updates['visual'].get('caption'):
        fragments.append(source_updates['visual']['caption'])
    require(updates['rendered_fragments'] == fragments and len(updates['asset_checks']) == 1,
            'Illustrated game update text or visual coverage differs')
    assets.append(verify_rendered_art(poster, source_updates['visual'], updates['asset_checks'][0], (574, 654, 310, 270)))
    source_personal = briefing['personal']
    require(''.join(personal['rendered_lines']) == ''.join(source_personal['lines']) and
            len(personal['asset_checks']) == 1, 'Illustrated personal note text or visual coverage differs')
    assets.append(verify_rendered_art(poster, source_personal['visual'], personal['asset_checks'][0], (607, 981, 279, 189)))
    return {'layout_version': 'illustrated-editorial-v2', 'role_portraits_checked': role_count,
            'visual_assets_checked': assets, 'rendered_visuals': len(assets)}


def verify_briefing(scan, summary, role_names, publication):
    briefing = summary.get('briefing')
    if briefing is None:
        return {'available': False}
    for section in ('data_changes', 'game_updates', 'personal'):
        require(isinstance(briefing.get(section), dict) and
                isinstance(briefing[section].get('lines'), list) and
                all(isinstance(line, str) and line for line in briefing[section]['lines']),
                'Weekly briefing section is incomplete: ' + section)
    week = summary.get('collection_scope') == 'collection_week'
    if week:
        supplied = read(scan['sources'][-1]['directory'] / '周报速览内容.json')
        require(all(briefing[key] == supplied[key] for key in ('personal', 'game_updates')),
                'Editorial note or news differs from this issue\'s reviewed briefing')
    else:
        personal_text = ''.join(briefing['personal']['lines']).replace(' ', '').replace('\n', '')
        require('将日报调整为周报，样本更多，更新压力更小' in personal_text or
                personal_text == '日报调整为周报积累更多样本，减轻更新压力',
                'Personal weekly announcement differs from the confirmed wording')
    comparison = briefing['data_comparison']
    originals = {source['lists']['run_id']: source for source in scan['sources']}
    first = scan['sources'][0]['lists']['run_id'] if week else '20261109_135100'
    require(comparison['baseline_run_id'] == first and
            comparison['current_run_id'] == summary['run_id'] and
            comparison['baseline_run_id'] in originals,
            'Briefing dated comparison sources differ')
    previous_matches, previous = single_sample(originals[comparison['baseline_run_id']]['details'], role_names)
    current_matches, current = single_sample(originals[comparison['current_run_id']]['details'], role_names)
    require(comparison['baseline_matches'] == previous_matches and comparison['current_matches'] == current_matches,
            'Briefing single-run match denominators differ')
    changes = []
    for _, camp in CAMPS:
        previous_total = previous_matches * (2 if camp == 'hunter' else 8)
        current_total = current_matches * (2 if camp == 'hunter' else 8)
        for hero in sorted(set(previous[camp]) | set(current[camp])):
            old, new = previous[camp].get(hero), current[camp].get(hero)
            old_rate, new_rate = old['rate_percent'] if old else '0.00', new['rate_percent'] if new else '0.00'
            changes.append({'camp': camp, 'hero_id': hero, 'name': (new or old)['name'],
                            'previous_picks': old['picks'] if old else 0,
                            'current_picks': new['picks'] if new else 0,
                            'previous_denominator': previous_total, 'current_denominator': current_total,
                            'previous_rate_percent': old_rate, 'current_rate_percent': new_rate,
                            'change_pp': str((Decimal(new_rate) - Decimal(old_rate)).quantize(Decimal('.01'))),
                            'previous_rank': old['rank'] if old else None, 'current_rank': new['rank'] if new else None})
    actual = comparison['changes']
    require(len(actual) == len(changes) and
            {(row['camp'], row['hero_id']): row for row in actual} ==
            {(row['camp'], row['hero_id']): row for row in changes}, 'Briefing per-role dated changes differ')
    selected = []
    for _, camp in CAMPS:
        candidates = [row for row in changes if row['camp'] == camp]
        selected.append(sorted(candidates, key=lambda row: (-abs(Decimal(row['change_pp'])), row['hero_id']))[0])
    require(comparison['selected_changes'] == selected, 'Briefing largest sample-rate changes differ')
    expected_lines = [f'有效对局 {previous_matches:,} → {current_matches:,} 场']
    for change in selected:
        camp = '追捕' if change['camp'] == 'hunter' else '逃生'
        name, delta = change['name'].split('（', 1)[0], Decimal(change['change_pp'])
        expected_lines.append(f"{camp} · {name} {'+' if delta > 0 else ''}{delta:.2f}个百分点")
    require(briefing['data_changes']['lines'] == expected_lines, 'Briefing displayed data change text differs')
    rendering = summary['images'][1].get('briefing_checks', [])
    require([entry['section'] for entry in rendering] == ['data_changes', 'game_updates', 'personal'],
            'Briefing rendered section order differs')
    if rendering[0].get('layout_version') == 'illustrated-editorial-v2':
        visual_report = verify_illustrated_briefing(summary, publication, rendering, selected)
    else:
        for entry in rendering:
            original_text = ''.join(line for item in briefing[entry['section']]['lines'] for line in item.splitlines())
            require(''.join(entry['rendered_lines']) == original_text and
                    entry['line_count'] == len(entry['rendered_lines']), 'Briefing rendered text differs from reviewed content')
        visual_report = {'layout_version': 'text-cards-v1'}
    news = briefing['game_updates'].get('news', [])
    require(isinstance(news, list), 'Game update source records must be a list')
    verified = 0
    for item in news:
        status = item.get('verification_status')
        require(status in ('verified', 'unverified', 'pending', 'unavailable'), 'Game update verification status is absent')
        if status != 'verified':
            continue
        url = urlparse(item.get('source_url', ''))
        require(url.scheme in ('https', 'http') and url.netloc and item.get('source_name') and
                item.get('title') and item.get('source_excerpt'), 'Verified game update source provenance is incomplete')
        for key in ('published_at', 'effective_at'):
            if item.get(key):
                datetime.datetime.fromisoformat(item[key].replace('Z', '+00:00'))
        if item.get('provenance_file'):
            path = (ROOT / item['provenance_file']).resolve()
            require(path.is_relative_to(ROOT) and digest(path) == item.get('source_sha256'),
                    'Game update source evidence checksum differs')
            evidence = read(path)
            normalise = lambda text: ''.join(character for character in text if not character.isspace() and
                                             character not in '\"“”‘’')
            require(evidence['source_url'] == item['source_url'] and
                    evidence['published_at'] == item['published_at'] and
                    normalise(item['source_excerpt']) in normalise(evidence['body_text']),
                    'Game update source text, URL or timestamp differs from saved evidence')
            for key in ('screenshot', 'page_snapshot'):
                if evidence.get(key):
                    require(digest(path.parent / evidence[key]['file']) == evidence[key]['sha256'],
                            'Game update saved source attachment checksum differs')
        if rendering[0].get('layout_version') == 'illustrated-editorial-v2' and item.get('effective_at'):
            require(briefing['game_updates']['release_date_label'] ==
                    datetime.datetime.fromisoformat(item['effective_at']).strftime('%m.%d'),
                    'Game update displayed release date differs from the source record')
        verified += 1
    return {'available': True, 'passed': True, 'previous_single_run_matches': previous_matches,
            'current_single_run_matches': current_matches, 'role_changes_checked': len(changes),
            'selected_changes': selected, 'news_records': len(news), 'verified_news_records': verified,
            'personal_announcement_verified': True, 'visual_verification': visual_report}


def verify_cover(summary, publication):
    """Rebuild the dynamic cover background and its exact title/date pixels."""
    require(summary.get('cover_layout') == 'douyin_hero_v1', 'Unexpected weekly cover layout')
    provenance = summary['cover_art']
    manifest_path = (ROOT / provenance['manifest']).resolve()
    require(manifest_path.is_relative_to(ROOT) and digest(manifest_path) == provenance['manifest_sha256'],
            'Weekly cover manifest path or checksum differs')
    manifest = read(manifest_path)
    require(manifest.get('source') == 'image_gen', 'Weekly cover image source differs')
    keys = manifest['reference_keys']
    require(len(keys) == len(set(keys)), 'Weekly cover has repeated character reference identities')
    skins = {}
    if summary['snapshot_date'] == '2026-11-20' and summary.get('collection_scope') == 'collection_week':
        skins = {'hunter:8': '不羁贝斯', 'hunter:10': '叛逆吉他'}
        require(set(keys) == set(skins), 'Expected the two requested band performers')
        path = (manifest_path.parent / manifest['skin_provenance_file']).resolve()
        require(path.parent == manifest_path.parent and digest(path) == manifest['skin_provenance_sha256'],
                'Band skin source record differs')
        originals = read(path)
        require(manifest['reference_sources'] == originals['roles'] and
                manifest['stage_reference'] == originals['visual_reference'], 'Band cover references differ from game asset records')
        stage = originals['visual_reference']
        require(digest(path.parent / stage['file']) == stage['sha256'], 'Official band preview checksum differs')
    elif 'board_usage' in summary and summary.get('collection_scope') != 'collection_week':
        require(set(keys) == {'hunter:11', 'hunter:12', 'hunter:10', 'survivor:11', 'survivor:17',
                              'survivor:15', 'survivor:5', 'survivor:7'},
                'Weekly cover character references differ from the final requested eight roles')
    catalog = read(ROOT / 'collector/data/poster_assets/avatars.json')
    references = manifest['reference_sources']
    require(len(references) == len(keys) and {entry['key'] for entry in references} == set(keys),
            'Weekly cover original reference provenance is incomplete')
    for entry in references:
        if skins:
            path = (ROOT / entry['file']).resolve()
            require(path.parent == manifest_path.parent and digest(path) == entry['sha256'] and
                    entry['skin_name'] == skins[entry['key']] and entry['source_type'] == 'installed_client_texture',
                    'An extracted game portrait differs from the requested band skin')
            with Image.open(path) as icon:
                require(icon.format == 'PNG' and list(icon.size) == entry['size'], 'Game portrait dimensions differ')
            continue
        original = catalog['roles'][entry['key']]
        allowed = {(ROOT / 'collector/data/poster_assets' / original[field]).resolve()
                   for field in ('icon', 'card') if original.get(field)}
        path = (ROOT / entry['file']).resolve()
        require(path in allowed and digest(path) == entry['sha256'], 'Weekly cover original portrait checksum differs')
        record = next(row for row in catalog['files'].values() if row['file'] == path.name)
        require(record['png_sha256'] == entry['sha256'], 'Weekly cover reference differs from the original portrait catalog')
    if manifest.get('reference_board'):
        reference_board = manifest['reference_board']
        require(digest(manifest_path.parent / reference_board['file']) == reference_board['sha256'],
                'Weekly cover reference contact sheet checksum differs')
    if manifest.get('prompts_file'):
        require(digest(manifest_path.parent / manifest['prompts_file']) == manifest['prompts_sha256'],
                'Weekly cover generation prompt archive checksum differs')
    master_path = (manifest_path.parent / manifest['file']).resolve()
    require(master_path.is_relative_to(ROOT) and digest(master_path) == manifest['sha256'],
            'Weekly cover master image checksum differs')
    with Image.open(master_path) as master:
        if manifest.get('size'):
            require(list(master.size) == manifest['size'], 'Weekly cover master dimensions differ')
        expected = ImageOps.fit(master.convert('RGB'), (1080, 1440), method=Image.Resampling.LANCZOS)
    drawing = ImageDraw.Draw(expected)
    display_font = ROOT / 'collector/data/poster_fonts/ZCOOLKuaiLe-Regular.ttf'

    def headline(x, y, text, size, color):
        font = ImageFont.truetype(str(display_font), size)
        while drawing.textlength(text, font=font) > 808:
            size -= 1
            font = ImageFont.truetype(str(display_font), size)
        for dx, dy in ((5, 6), (0, 0)):
            drawing.text((x + dx, y + dy), text, font=font, anchor='lt',
                         fill='#1a3437' if dx else color, stroke_width=2, stroke_fill='#07151c')

    headline(76, 177, '惊魂夜', 94, '#c5d9d3')
    headline(71, 288, '巅峰排行榜', 130, '#fff0cd')
    require(summary['issue_label'] == '周报', 'Weekly cover issue label differs')
    date_text = summary['snapshot_date'].replace('-', '.') + '  ·  ' + summary['issue_label']
    body_font = ImageFont.truetype(str(ROOT / 'collector/data/poster_fonts/NotoSansSC-VF.ttf'), 31)
    axes = body_font.get_variation_axes()
    body_font.set_variation_by_axes([850] + [axis['default'] for axis in axes[1:]])
    drawing.text((80, 454), date_text, font=body_font, fill='#c2cfbf', anchor='lt')
    with Image.open(publication / summary['images'][0]['name']) as delivered:
        require(ImageChops.difference(expected, delivered.convert('RGB')).getbbox() is None,
                'Delivered cover background, title or report date differs from the independently rebuilt image')
    return {'passed': True, 'manifest': provenance['manifest'], 'manifest_sha256': provenance['manifest_sha256'],
            'master_sha256': manifest['sha256'], 'reference_keys': keys,
            'title': '惊魂夜巅峰排行榜', 'date_text': date_text, 'full_png_pixels_verified': True,
            **({'skins': skins} if skins else {})}


def verify_maps(scan, summary, names, map_ids, publication):
    chapter = summary['map_chapter']
    require(map_ids.keys() == scan['effective'].keys(), 'Some effective games lack a map in the original archive')
    require(chapter['as_of'] == summary['snapshot_date'] and chapter['week_start'] == summary['week_start']
            and chapter['actual_first_start'] == summary['battle_time_min']
            and chapter['actual_last_start'] == summary['battle_time_max']
            and chapter['displayed_hunter_rank_limit'] == 5, 'Map dates or displayed rank limit differ')
    path = (ROOT / chapter['approved_source']).resolve()
    require(path.is_relative_to(ROOT / 'outputs/weekly_images') and digest(path) == chapter['approved_sha256'],
            'Approved map chapter path or checksum differs')
    approved = read(path)
    require({k: v for k, v in approved.items() if k != 'images'} ==
            {k: v for k, v in chapter.items() if k not in ('approved_source', 'approved_sha256')},
            'Published map data differs from the approved chapter')
    expected_order = [entry['lists']['run_id'] for entry in scan['sources']]
    require([s['batch'] for s in chapter['sources']] == expected_order, 'Map capture order differs')
    seen = set()
    for source, row in zip(scan['sources'], chapter['sources']):
        bids = map_ids.keys() & source['details']['battles'].keys()
        receipt = read(source['directory'] / '采集验收.json')
        require(row['valid_games'] == len(bids) == receipt['valid_matches'] and row['new_games'] == len(bids - seen)
                and row['unavailable_details'] == receipt['missing_match_details']
                and row['status'] == receipt['status'] and row['collection_date'] == receipt['collection_date']
                and row['hunter_board_size'] == len(source['lists']['ranks']['158']), 'Map capture sample differs')
        seen.update(bids)

    outcomes = collections.defaultdict(collections.Counter)
    for bid, people in scan['effective'].items():
        outcome = next(result for camp, _, result in people.values() if camp == 'hunter')
        outcomes[map_ids[bid]][outcome] += 1

    def check_outcomes(entry, counts):
        total = sum(counts.values())
        require(entry['games'] == total, 'Map result denominator differs')
        for column, outcome in (('hunter_win', 'win'), ('draw', 'tie'), ('escape_win', 'loss')):
            require(entry[column] == {'count': counts[outcome], 'percent': rounded(counts[outcome], total, 100) if total else None},
                    'Map outcome counts or rates differ')

    check_outcomes(chapter['overall'], sum(outcomes.values(), collections.Counter()))
    selection = historical_board_sample(scan)
    keys = selection['keys']['hunter']
    require(chapter['board_hunter_sample'] == {
        'board_players': len(selection['members']['hunter']), 'public_players': len(selection['public_members']['hunter']),
        'players_with_picks': len({avatar for _, avatar in keys}), 'games_with_picks': len({bid for bid, _ in keys}),
        'picks': len(keys), 'deduplication_key': ['battle_id', 'avatar_id']}, 'Map personal pick coverage differs')
    require([(m['map_id'], m['name']) for m in chapter['maps']] == list(MAP_NAMES.items()), 'Map IDs or order differ')
    for entry in chapter['maps']:
        area = entry['map_id']
        check_outcomes(entry, outcomes[area])
        own = [(bid, avatar) for bid, avatar in keys if map_ids[bid] == area]
        require(entry['hunter_picks'] == len(own) and entry['players_with_hunter_picks'] == len({a for _, a in own})
                and entry['games_with_hunter_picks'] == len({b for b, _ in own}), 'Map personal pick denominator differs')
        counts = collections.Counter(scan['effective'][bid][avatar][1] for bid, avatar in own)
        expected = [{'rank': 1 + sum(other > n for other in counts.values()), 'hero_id': hero,
                     'name': names['hunter', hero], 'picks': n, 'percent': rounded(n, len(own), 100)}
                    for hero, n in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]
        require(entry['hunter_roles'] == expected, 'Map hunter choices differ: ' + entry['name'])
    # All five approved pages retain their exact pixels outside the page counter.
    labels = ['总体追逃胜率', *MAP_NAMES.values()]
    for position, label in enumerate(labels, 1):
        original = path.parent / f'{position:02}_{label}.png'
        require(digest(original) == approved['images'][original.name], 'Approved map image checksum differs')
        delivered = publication / summary['images'][position + 8]['name']
        with Image.open(original) as old, Image.open(delivered) as new:
            box = ImageChops.difference(old.convert('RGB'), new.convert('RGB')).getbbox()
            require(box and 780 <= box[0] < box[2] <= 895 and 1190 <= box[1] < box[3] <= 1216,
                    'Repaginated map image differs outside its page counter: ' + label)
    return {'passed': True, 'games': len(map_ids), 'own_hunter_picks': len(keys),
            'maps_checked': len(MAP_NAMES), 'approved_image_bodies_verified': len(labels),
            'missing_details_per_batch': {s['batch']: s['unavailable_details'] for s in chapter['sources']}}


def verify(publication):
    publication = Path(publication).resolve()
    summary = read(publication / '图片数据与口径.json')
    require(summary.get('report_type') == 'weekly_cumulative', 'Expected a cumulative weekly publication')
    directories, provenance = [], summary['source_provenance']
    for source in provenance:
        found = []
        for filename, expected_hash in source['files'].items():
            path = (ROOT / filename).resolve()
            require(path.is_relative_to(ROOT / 'capture/analysis') and digest(path) == expected_hash,
                    'Original source path or checksum differs')
            if path.name == 'rank_battles.json':
                found.append(path.parent)
        require(len(found) == 1, 'Expected one original detail file per source')
        directories.extend(found)
    require(len(set(directories)) == len(directories), 'Repeated source directory')
    week = summary.get('collection_scope') == 'collection_week'
    require(week == ('map_chapter' in summary), 'The map publication and the collection-week scope must agree')
    available = set()
    receipts = None
    if week:
        receipts = {}
        end = datetime.date.fromisoformat(summary['snapshot_date'])
        start = end - datetime.timedelta(days=end.weekday())
        require(summary['week_start'] == start.isoformat(), 'Collection-week start differs')
        for path in (ROOT / 'capture/analysis').glob('*/采集验收.json'):
            receipt = read(path)
            if (receipt.get('passed') is True and receipt['status'] in ('complete', 'archived_with_missing_details')
                    and start <= datetime.date.fromisoformat(receipt['collection_date']) <= end):
                require(receipt['run_id'] == path.parent.name, 'Receipt run identity differs')
                receipts[path.parent.resolve()] = receipt
        available = set(receipts)
    else:
        for path in (ROOT / 'capture/analysis').glob('*/rank_battles.json'):
            lists_path = path.parent / 'rank_lists.json'
            if not lists_path.is_file():
                continue
            lists, details = read(lists_path), read(path)
            if (lists.get('phase') == 'lists_complete' and details.get('phase') == 'details_complete' and
                    datetime.datetime.fromtimestamp(details['finished_at'], CST).date().isoformat() <= summary['snapshot_date']):
                available.add(path.parent.resolve())
    require(set(directories) == available, 'A retained completed original source is omitted or unexpected')
    scan = scan_sources(directories, receipts)
    require(scan['sources'][-1]['lists']['run_id'] == summary['run_id'], 'Latest roster differs from report identity')
    require(datetime.datetime.fromtimestamp(scan['sources'][-1]['details']['finished_at'], CST).date().isoformat() ==
            summary['snapshot_date'], 'Latest collection date differs from report date')
    for source, expected in zip(scan['sources'], provenance):
        require(source['lists']['run_id'] == expected['run_id'] and
                source['lists']['started_at'] == expected['started_at'] and
                source['details']['finished_at'] == expected['finished_at'] and
                len(source['details']['battles']) == expected['raw_matches'] and
                source['added_unique_matches'] == expected['added_unique_matches'], 'Source provenance counts differ')
    raw, effective = scan['raw'], scan['effective']
    require(summary['deduplication']['unique_raw_matches'] == len(raw) and
            summary['deduplication']['raw_match_rows'] == len(raw) + scan['duplicate_rows'] and
            summary['deduplication']['duplicate_match_rows_removed'] == scan['duplicate_rows'] and
            summary['deduplication']['overlapping_identity_conflicts'] == 0,
            'Independent cross-run deduplication totals differ')
    require(summary['match_count'] == len(effective) and summary['participant_picks'] == len(effective) * 10,
            'Independent effective match or participant total differs')
    times = [datetime.datetime.fromtimestamp(raw[bid]['game_start_time'], CST).isoformat() for bid in effective]
    require(summary['battle_time_min'] == min(times) and summary['battle_time_max'] == max(times),
            'Actual match time range differs')
    role_names = read(ROOT / 'collector/data/role_names.json')
    names, counts = {}, collections.Counter()
    for people in effective.values():
        for camp, hero, _ in people.values():
            prefix = 'OGC2_DENFENDER_CHAR_' if camp == 'hunter' else 'OGC2_ATTACKER_CHAR_'
            job, person = role_names[prefix + 'NAME' + str(hero)], role_names[prefix + 'FULLNAME' + str(hero)]
            names[camp, hero] = person + '（' + job + '）' if person != job else job
            counts[camp, hero] += 1
    for _, camp in CAMPS:
        side, roles, previous, rank = summary['sides'][camp], [], None, 0
        total = sum(count for (role_camp, _), count in counts.items() if role_camp == camp)
        for position, (hero, count) in enumerate(sorted(((hero, count) for (role_camp, hero), count in counts.items()
                                                        if role_camp == camp), key=lambda row: (-row[1], row[0])), 1):
            if count != previous:
                rank = position
            roles.append({'hero_id': hero, 'name': names[camp, hero], 'picks': count,
                          'pick_rate_percent': rounded(count, total, 100), 'rank': rank})
            previous = count
        require(side['sample_picks'] == total and side['roles'] == roles, 'Independent role ranking differs: ' + camp)
    map_ids = {} if week else None
    metrics = verify_metrics(scan, summary, names, map_ids)
    usage = verify_board_usage(scan, summary, role_names, publication) if 'board_usage' in summary else None
    preferences = verify_preferences(scan, summary, role_names) if usage is None else None
    coverage = verify_coverage(scan, summary)
    briefing = verify_briefing(scan, summary, role_names, publication)
    cover = verify_cover(summary, publication)
    maps = verify_maps(scan, summary, names, map_ids, publication) if week else None
    source_path = (ROOT / summary['source_file']).resolve()
    require(source_path.is_relative_to(publication / '数据归档') and digest(source_path) == summary['source_sha256'],
            'Aggregated archive path or checksum differs')
    images = summary['images']
    labels = ['封面', '追捕出场率', '逃生出场率', '追捕组合', '逃生表现', '追捕表现',
              '榜前追捕使用量' if usage else '榜前追捕常用角色',
              '榜前逃生使用量' if usage else '榜前逃生常用角色', '统计口径说明']
    if briefing['available']:
        labels.insert(1, '本周信息速览')
    if maps:
        labels[-1:-1] = ['总体追逃胜率', *MAP_NAMES.values()]
    require(summary['page_count'] == len(labels), 'Weekly total page count differs')
    require([entry['name'] for entry in images] ==
            [f'{index:02}_{label}_{summary["snapshot_date"]}.png' for index, label in enumerate(labels, 1)],
            'Weekly image count or page order differs')
    for entry in images:
        path = publication / entry['name']
        require(Path(entry['name']).name == entry['name'] and digest(path) == entry['sha256'],
                'Delivered image path or checksum differs')
        with Image.open(path) as picture:
            require(picture.format == 'PNG' and picture.size == (1080, 1440), 'Delivered poster format differs')
            picture.verify()
    for reference in summary.get('historical_summary_references', []):
        require(reference['included_in_match_totals'] is False and
                digest(ROOT / reference['file']) == reference['sha256'], 'Historical summary reference differs')
    count_label = '十五图' if maps else '十图' if briefing['available'] else '九图'
    package = publication / ('抖音周报' + count_label + '发布包_' + summary['snapshot_date'] + '.zip')
    with zipfile.ZipFile(package) as archive:
        expected_files = [entry['name'] for entry in images] + ['发布配文.txt']
        require(archive.namelist() == expected_files if maps else sorted(archive.namelist()) == sorted(expected_files),
                'Weekly publication archive contents or order differ')
        for filename in expected_files:
            require(archive.read(filename) == (publication / filename).read_bytes(), 'Packaged output differs: ' + filename)
    return {'passed': True, 'report_type': 'weekly_cumulative', 'run_id': summary['run_id'],
            'source_runs': [source['lists']['run_id'] for source in scan['sources']],
            'unique_raw_matches': len(raw), 'duplicate_match_rows_removed': scan['duplicate_rows'],
            'effective_matches': len(effective), 'participant_picks': len(effective) * 10,
            'roles_checked': len(counts), 'images_checked': len(images), 'package_verified': True,
            'metrics': metrics, 'preferences': preferences, 'board_usage': usage,
            'public_coverage': coverage, 'briefing': briefing, 'cover': cover,
            **({'map_chapter': maps} if maps else {}),
            'method': 'Independent original-source join, complete human-only 2v8 filter, indexed full-field recount and dated board self-history reconciliation'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publication', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = verify(args.publication)
    if args.output:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True))


if __name__ == '__main__':
    main()
