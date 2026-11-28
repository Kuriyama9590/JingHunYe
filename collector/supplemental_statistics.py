"""Derive pair frequency and per-pick metrics from verified full responses.

The effective sample is exactly import_snapshot.prepare's sample. Event times
are occurrence timestamps, never durations to add together.
"""
import collections
import hashlib
import json
import math
import sys
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent / 'server'))
from import_snapshot import prepare
from full_response_archive import iter_full_responses


METRIC_SEMANTICS_VERSION = 'full-response-per-pick-v3'
SURVIVOR_METRIC_SEMANTICS_VERSION = 'full-response-per-pick-v2'
LEGACY_METRIC_SEMANTICS_VERSION = 'full-response-per-pick-v1'
METRICS_V1 = {
    'charge': {
        'label': '场均充能进度', 'source_field': 'decryption_progress',
        'unit': '进度点/人次', 'unit_confirmed': True,
        'unit_note': '原始进度值；不将100点解释为一台装置或补成百分比。',
        'definition': 'decryption_progress原始值合计 / 有返回数值的该角色出场人次。',
    },
    'kite': {
        'label': '场均牵制值', 'source_field': 'duration_restraint',
        'unit': '原始值/人次', 'unit_confirmed': False,
        'unit_note': '保存并平均原始时长字段；本地归档未能核实显示换算，不声明为秒。',
        'definition': 'duration_restraint原始值合计 / 有返回数值的该角色出场人次。',
    },
    'rescue': {
        'label': '场均救援', 'source_field': 'rescue_count',
        'unit': '次/人次', 'unit_confirmed': True,
        'unit_note': '使用rescue_count，不以救援评分或事件时间替代。',
        'definition': 'rescue_count合计 / 有返回数值的该角色出场人次。',
    },
    'control': {
        'label': '场均控制事件', 'source_field': 'control_hunter_records',
        'unit': '次/人次', 'unit_confirmed': True,
        'unit_note': '每条记录计一次；time为事件发生时刻，不是控制持续时长。',
        'definition': 'control_hunter_records列表长度合计 / 有返回列表的该角色出场人次。',
    },
}
METRICS = {key: dict(value) for key, value in METRICS_V1.items()}
METRICS['control'] = {
    'label': '场均控制计数', 'source_field': 'add_stun_count',
    'unit': '次/人次', 'unit_confirmed': True,
    'unit_note': '使用专用计数字段add_stun_count；本期逐人与board_hit相同并对应眩晕评分，'
                 '不以事件列表长度或time代替，不推断控制持续时长；尚未与游戏面板逐场对照。',
    'definition': 'add_stun_count原始计数合计 / 有返回数值的该角色出场人次。',
}
HUNTER_METRICS = {
    'hit': {
        'label': '场均命中', 'source_field': 'hit_count',
        'unit': '次/人次', 'unit_confirmed': True,
        'unit_note': '使用hit_count专用计数；不以hit_records条数、命中评分或伤害替代。'
                     '不同角色的事件列表与计数可能不同，沿用游戏原始计数规则。',
        'definition': 'hit_count原始计数合计 / 有返回数值的该追捕角色出场人次。',
    },
    'knockdown': {
        'label': '场均击倒', 'source_field': 'knockdown_count',
        'unit': '次/人次', 'unit_confirmed': True,
        'unit_note': '使用knockdown_count专用总击倒计数；不使用knock_down_when_*条件计数、'
                     '击倒评分或事件时间；同一逃生者重复被击倒可多次计入，不是击倒人数。',
        'definition': 'knockdown_count原始计数合计 / 有返回数值的该追捕角色出场人次。',
    },
}


def metric_definitions(metric_semantics_version):
    if metric_semantics_version in (METRIC_SEMANTICS_VERSION, SURVIVOR_METRIC_SEMANTICS_VERSION):
        return METRICS
    if metric_semantics_version == LEGACY_METRIC_SEMANTICS_VERSION:
        return METRICS_V1
    raise ValueError('Unknown supplemental metric semantics version')


def _rounded(numerator, denominator, scale=1):
    return str((Decimal(numerator) * scale / Decimal(denominator)).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP))


def _hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _metric_value(key, value, definitions=METRICS):
    if definitions[key]['source_field'] == 'control_hunter_records':
        if not isinstance(value, list):
            raise ValueError('Control events must be a list')
        for event in value:
            if not isinstance(event, dict) or not isinstance(event.get('avatar_id'), str) or not event['avatar_id']:
                raise ValueError('Control event has no participant identity')
            time = event.get('time')
            if type(time) not in (int, float) or not math.isfinite(time) or time < 0:
                raise ValueError('Control event time must be a finite occurrence timestamp')
        return len(value)
    # These count/progress/duration fields are integers in the captured
    # response schema. Do not silently accept strings, booleans or new units.
    if type(value) is not int or value < 0:
        raise ValueError('Metric must be a nonnegative integer: ' + key)
    return value


def _metric_report(key, sample_counts, names, values, definitions=METRICS, camp='survivor', *,
                   minimum_observed_picks=1):
    if type(minimum_observed_picks) is not int or minimum_observed_picks < 1:
        raise ValueError('Minimum observed picks must be a positive integer')
    result = dict(definitions[key])
    ranked, unranked = [], []
    for hero, picks in sample_counts.items():
        counts = values[hero]
        observed = counts['observed_picks']
        role = {
            'hero_id': hero, 'name': names[camp, hero], 'sample_picks': picks,
            'observed_picks': observed, 'missing_picks': counts['missing_picks'],
            'null_picks': counts['null_picks'],
            'unavailable_picks': counts['missing_picks'] + counts['null_picks'],
            'total': counts['total'] if observed else None,
            'average': _rounded(counts['total'], observed) if observed else None,
            'rank': None,
        }
        if observed >= minimum_observed_picks:
            ranked.append(role)
        else:
            unranked.append(role)
    ranked.sort(key=lambda row: (-Fraction(row['total'], row['observed_picks']), row['hero_id']))
    previous, rank = None, 0
    for index, role in enumerate(ranked, 1):
        exact = Fraction(role['total'], role['observed_picks'])
        if exact != previous:
            rank = index
        role['rank'] = rank
        previous = exact
    roles = ranked + sorted(unranked, key=lambda row: row['hero_id'])
    result.update({
        'sample_picks': sum(sample_counts.values()),
        'observed_picks': sum(r['observed_picks'] for r in roles),
        'missing_picks': sum(r['missing_picks'] for r in roles),
        'null_picks': sum(r['null_picks'] for r in roles),
        'unavailable_picks': sum(r['unavailable_picks'] for r in roles),
        'roles': roles, 'leader': next((r for r in roles if r['rank'] == 1), None),
        'leaders': [r for r in roles if r['rank'] == 1],
        'ranking_definition': '按未四舍五入的均值降序；相同均值并列，后续跳位；无可用值不排名。',
    })
    if minimum_observed_picks > 1:
        result['ranking_definition'] = (f'每个角色该项至少有 {minimum_observed_picks} 人次有效记录才参评。'
                                        '按未取整的均值降序，同均值并列，后续名次跳位。')
    result['total'] = sum(r['total'] for r in roles if r['total'] is not None) if result['observed_picks'] else None
    result['average'] = _rounded(result['total'], result['observed_picks']) if result['observed_picks'] else None
    return result


def summarize_supplemental(source_path, source_data, metric_semantics_version=METRIC_SEMANTICS_VERSION):
    """Validate the full archive/index, then summarize exactly the allowed picks.

    Missing fields, explicit null and numeric zero remain distinguishable. The
    original JSONL is read only; no output or pointers are written here.
    """
    definitions = metric_definitions(metric_semantics_version)
    source_path = Path(source_path).resolve()
    source_payload = source_path.read_bytes()
    if json.loads(source_payload) != source_data:
        raise ValueError('Supplemental source path and supplied source data differ')
    if source_data.get('stat_scope') != 'all_participants':
        raise ValueError('Supplemental statistics require all-participant scope')
    archive = source_data.get('full_response_archive')
    if not isinstance(archive, dict):
        raise ValueError('Supplemental statistics require the complete original archive')
    filename = archive.get('file')
    if not isinstance(filename, str) or Path(filename).name != filename or filename in ('.', '..'):
        raise ValueError('Invalid full-response archive filename')
    path = source_path.parent / filename
    archive_hash = _hash(path)
    if archive_hash != archive.get('sha256'):
        raise ValueError('Full-response archive checksum differs')
    details_path = source_path.parent / 'rank_battles.json'
    details_payload = details_path.read_bytes()
    details = json.loads(details_payload)
    if details.get('run_id') != source_data.get('run_id'):
        raise ValueError('Mixed collection batch in full-response index')
    expected = details.get('full_response_index', {})
    compact = details.get('battles', {})
    storage = details.get('full_response_storage', {})
    if not expected or set(expected) != set(compact) or archive.get('unique_battles') != len(expected):
        raise ValueError('Full-response index is incomplete')
    for entry in expected.values():
        if (not isinstance(entry, dict) or type(entry.get('record_index')) is not int or
                entry['record_index'] < 1 or not isinstance(entry.get('line_sha256'), str) or
                len(entry['line_sha256']) != 64 or
                any(c not in '0123456789abcdef' for c in entry['line_sha256'])):
            raise ValueError('Invalid full-response index entry')
    names, battles, records, _ = prepare(source_data)
    effective = {(bid, avatar): (camp, hero, outcome) for bid, avatar, camp, hero, outcome in records}
    if not set(battles).issubset(expected):
        raise ValueError('An effective match has no full-response index')
    sample_counts = collections.Counter(hero for _, _, camp, hero, _ in records if camp == 'survivor')
    include_hunter_metrics = metric_semantics_version == METRIC_SEMANTICS_VERSION
    hunter_sample_counts = collections.Counter(hero for _, _, camp, hero, _ in records if camp == 'hunter')
    values = {key: collections.defaultdict(collections.Counter) for key in definitions}
    hunter_values = {key: collections.defaultdict(collections.Counter) for key in HUNTER_METRICS}
    pair_counts, seen, included = collections.Counter(), set(), set()
    count, player_records = 0, 0
    for index, digest, record in iter_full_responses(path, source_data['run_id']):
        count += 1
        bid = record['battle_id']
        entry = expected.get(bid)
        if entry is None:
            raise ValueError('Unrequested match in full-response archive')
        if index != entry.get('record_index'):
            continue
        if digest != entry.get('line_sha256'):
            raise ValueError('Indexed full-response line checksum differs: ' + bid)
        seen.add(bid)
        battle, saved = record['battle'], compact[bid]
        for field in ('battle_id', 'match_type', 'original_match_type', 'game_start_time'):
            if battle.get(field) != saved.get(field):
                raise ValueError('Full and compact match metadata differ: ' + field)
        people = battle.get('player_info', {})
        if not isinstance(people, dict) or set(people) != set(saved.get('player_info', {})):
            raise ValueError('Full and compact participant identities differ')
        player_records += len(people)
        if bid not in battles:
            continue
        if battle.get('match_type') != 1347 or battle.get('original_match_type') != 1347:
            raise ValueError('Effective full response has a different match mode')
        if len(people) != 10:
            raise ValueError('Effective full response does not have ten participants')
        hunters = []
        for avatar, person in people.items():
            expected_person = effective.get((bid, avatar))
            if expected_person is None:
                raise ValueError('Full response participant is outside effective sample')
            camp, hero, outcome = expected_person
            extra = person.get('match_extra_info', {})
            if (extra.get('hero_id') != hero or extra.get('is_escaper') != int(camp == 'survivor') or
                    type(extra.get('is_ai')) is not int or extra['is_ai'] != 0):
                raise ValueError('Full response role, camp or AI flag differs from effective sample')
            if (type(extra.get('is_win')) is not int or type(extra.get('is_tie')) is not int or
                    (extra['is_win'], extra['is_tie']) not in ((0, 0), (0, 1), (1, 0))):
                raise ValueError('Full response has invalid outcome flags')
            raw_outcome = ('win' if extra.get('is_win') == 1 else
                           'tie' if extra.get('is_tie') == 1 else
                           'loss' if extra.get('is_win') == 0 and extra.get('is_tie') == 0 else None)
            if raw_outcome != outcome:
                raise ValueError('Full response outcome differs from effective sample')
            included.add((bid, avatar))
            if camp == 'hunter':
                hunters.append(hero)
                if not include_hunter_metrics:
                    continue
            camp_definitions = definitions if camp == 'survivor' else HUNTER_METRICS
            camp_values = values if camp == 'survivor' else hunter_values
            for key, definition in camp_definitions.items():
                field, totals = definition['source_field'], camp_values[key][hero]
                if field not in extra:
                    totals['missing_picks'] += 1
                elif extra[field] is None:
                    totals['null_picks'] += 1
                else:
                    totals['total'] += _metric_value(key, extra[field], camp_definitions)
                    totals['observed_picks'] += 1
        if len(hunters) != 2:
            raise ValueError('Effective match must have exactly two hunters')
        pair_counts[tuple(sorted(hunters))] += 1
    if seen != set(expected) or count != storage.get('records'):
        raise ValueError('Full-response archive/index is incomplete')
    if player_records != archive.get('player_records') or included != set(effective):
        raise ValueError('Full-response participant coverage is incomplete')
    pairs = []
    previous, rank = None, 0
    for position, (heroes, matches) in enumerate(sorted(pair_counts.items(), key=lambda item: (-item[1], item[0])), 1):
        if matches != previous:
            rank = position
        pairs.append({'rank': rank, 'hero_ids': list(heroes),
                      'names': [names['hunter', hero] for hero in heroes],
                      'matches': matches, 'match_rate_percent': _rounded(matches, len(battles), 100)})
        previous = matches
    result = {
        'schema_version': 1, 'metric_semantics_version': metric_semantics_version,
        'run_id': source_data['run_id'], 'match_count': len(battles),
        'participant_picks': len(records),
        'archive_provenance': {
            'file': filename, 'sha256': archive_hash,
            'source_file': source_path.name, 'source_sha256': hashlib.sha256(source_payload).hexdigest(),
            'index_file': details_path.name, 'index_sha256': hashlib.sha256(details_payload).hexdigest(),
            'records_retained': count, 'unique_battles': len(seen), 'player_records': player_records,
            'indexed_lines_verified': len(seen), 'effective_records_verified': len(included),
        },
        'hunter_pairs': {
            'sample_matches': len(battles),
            'definition': '每个有效对局按两名追捕角色的无序组合计一次；同角色组合保留两次角色ID。',
            'ranking_definition': '按同场局数降序；相同局数并列，后续跳位；前三展示三种组合。',
            'rate_definition': '该组合同场局数 / 全部有效对局数。',
            'pairs': pairs, 'top_three': pairs[:3],
        },
        'survivor_metrics': {
            'sample_picks': sum(sample_counts.values()),
            'average_definition': '按角色出场人次平均；同局同角色逐人累计；零参与均值，缺失和null不补零。',
            'comparison_note': '各角色样本量不同，最高均值不代表因果或强度；未设最低样本门槛。',
            'metrics': {key: _metric_report(key, sample_counts, names, values[key], definitions) for key in definitions},
        },
    }
    if include_hunter_metrics:
        result['hunter_metrics'] = {
            'sample_picks': sum(hunter_sample_counts.values()),
            'average_definition': '按追捕角色出场人次平均；同局同角色逐人累计；零参与均值，缺失和null不补零。',
            'comparison_note': '按场均计数排名，不是总次数排名；各角色样本量不同，最高均值不代表因果或强度；未设最低样本门槛。',
            'metrics': {key: _metric_report(key, hunter_sample_counts, names, hunter_values[key], HUNTER_METRICS, camp='hunter')
                        for key in HUNTER_METRICS},
        }
    return result
