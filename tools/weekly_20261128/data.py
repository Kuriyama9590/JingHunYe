"""Recompute the 2026-11-28 edition from the accepted opening-night archive."""

import hashlib
import json
import sys
from collections import Counter
from datetime import date, datetime, time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'collector'))
sys.path.insert(0, str(ROOT / 'server'))

from board_player_usage import select_board_records
from build_daily_posters import percentage
from build_weekly_publication import WEEKLY_PERFORMANCE_MINIMUM_PICKS, summarize_metrics
from import_snapshot import CST, prepare
from weekly_map_statistics import MAP_NAMES, outcome_summary, read_batch


DATE = date(2026, 11, 28)
RUN_ID = '20261128_101626'
ARCHIVE = ROOT / 'capture' / 'analysis' / RUN_ID
PLAYER_SOURCE = '全员发布原始汇总.json'
CUTOFF = datetime(2026, 11, 27, 18, tzinfo=CST)
CAMPS = ('hunter', 'survivor')


def _load(path):
    return json.loads(path.read_bytes())


def _role_rows(picks, active_roles, names, camp):
    total = picks.total()
    previous, rank = None, 0
    ranking = []
    for position, hero in enumerate(sorted(active_roles, key=lambda item: (-picks[item], item)), 1):
        count = picks[hero]
        if count != previous:
            rank = position
        ranking.append({
            'id': hero, 'name': names[camp, hero], 'count': count,
            'percent': float(percentage(count, total)) if total else 0.0, 'rank': rank,
        })
        previous = count
    return ranking


def _pick_rows(all_picks, board_picks, names, camp):
    return {
        'all': _role_rows(all_picks, all_picks, names, camp),
        'board': _role_rows(board_picks, all_picks, names, camp),
    }


def _outcomes(matches):
    summary = outcome_summary(Counter(record[2] for record in matches))
    for key in ('hunter_win', 'draw', 'escape_win'):
        percent = summary[key]['percent']
        summary[key]['percent'] = float(percent) if percent is not None else None
    return summary


def _performance(metric_data):
    result = {}
    for camp in CAMPS:
        result[camp] = []
        for key, metric in metric_data[camp + '_metrics']['metrics'].items():
            rows = []
            for role in metric['roles']:
                mean = role['average']
                rows.append({
                    'id': role['hero_id'], 'name': role['name'],
                    'mean': float(mean) if mean is not None else None,
                    'samples': role['observed_picks'], 'rank': role['rank'],
                    'sample_picks': role['sample_picks'], 'missing_picks': role['missing_picks'],
                    'null_picks': role['null_picks'],
                })
            result[camp].append({
                'key': key, 'metric': metric['label'], 'unit': metric['unit'], 'rows': rows,
                'source_field': metric['source_field'], 'minimum_samples': metric_data['minimum_observed_picks'],
                **{field: metric[field] for field in (
                    'sample_picks', 'observed_picks', 'missing_picks', 'null_picks', 'unavailable_picks',
                )},
            })
    return result


def _liwen_reference():
    archive = ARCHIVE.with_name('20261120_123210')
    expected = _load(archive / '归档文件校验.json')['files'][PLAYER_SOURCE]['sha256']
    source = (archive / PLAYER_SOURCE).read_bytes()
    if hashlib.sha256(source).hexdigest() != expected:
        raise ValueError('礼温的版本前对照档案校验失败')
    _, stamps, records, _ = prepare(json.loads(source))
    evening = date(2026, 11, 19)
    start = datetime.combine(evening, time(18), CST).isoformat()
    end = datetime.combine(evening, time.max, CST).isoformat()
    match_ids = {bid for bid, stamp in stamps.items() if start <= stamp <= end}
    counts = Counter(hero for bid, _, camp, hero, _ in records if camp == 'hunter' and bid in match_ids)
    count = counts[8]
    return {
        'date': evening.isoformat(), 'matches': len(match_ids), 'count': count,
        'denominator': counts.total(), 'percent': float(percentage(count, counts.total())),
        'rank': 1 + sum(value > count for value in counts.values()),
    }


def build_data():
    """Build counts, percentages and per-field means for this one edition."""
    receipt = _load(ARCHIVE / '采集验收.json')
    if (receipt['run_id'] != RUN_ID or receipt['collection_date'] != DATE.isoformat()
            or not receipt['passed'] or not receipt['detail_coverage_complete']):
        raise ValueError('本期须使用完整且通过验收的单批归档')

    archived_matches, _, lists = read_batch(ARCHIVE)
    details = _load(ARCHIVE / 'rank_battles.json')
    names, stamps, records, _ = prepare(_load(ARCHIVE / PLAYER_SOURCE))
    names = {role: value.partition('（')[0] for role, value in names.items()}
    matches = {bid: row for bid, row in archived_matches.items() if datetime.fromisoformat(row[0]) >= CUTOFF}
    stamps = {bid: stamps[bid] for bid in matches}
    records = [row for row in records if row[0] in matches]
    board_records, _, _, _ = select_board_records([lists], records)

    picks = {}
    map_picks = {}
    for scope, source in [('all', records), ('board', board_records)]:
        picks[scope] = {camp: Counter() for camp in CAMPS}
        map_picks[scope] = {map_id: Counter() for map_id in MAP_NAMES}
        for bid, _, camp, hero, _ in source:
            picks[scope][camp][hero] += 1
            if camp == 'hunter':
                map_picks[scope][matches[bid][1]][hero] += 1

    totals = {camp: picks['all'][camp].total() for camp in CAMPS}
    if (len(archived_matches), len(matches), len(details['battles']), totals) != (
        receipt['valid_matches'], 2509, receipt['raw_matches'], {'hunter': 5018, 'survivor': 20072},
    ):
        raise ValueError('首夜对局总数或阵营人次与复核数据不符')

    overall = {
        'outcomes': _outcomes(matches.values()),
        'picks': {camp: _pick_rows(picks['all'][camp], picks['board'][camp], names, camp) for camp in CAMPS},
    }
    maps = []
    for map_id, name in MAP_NAMES.items():
        outcomes = _outcomes(row for row in matches.values() if row[1] == map_id)
        all_picks = map_picks['all'][map_id]
        if all_picks.total() != 2 * outcomes['games']:
            raise ValueError(f'{name}的对局数与追捕席位数不符')
        maps.append({
            'id': map_id, 'name': name, 'outcomes': outcomes,
            'picks': _pick_rows(all_picks, map_picks['board'][map_id], names, 'hunter'),
        })

    metric_data = summarize_metrics(
        [(ARCHIVE, lists, details)], names, stamps, records, board_records,
        minimum_observed_picks=WEEKLY_PERFORMANCE_MINIMUM_PICKS,
    )
    return {
        'date': DATE.isoformat(), 'issue': 3, 'run_id': RUN_ID,
        'matches': len(matches), 'raw_matches': receipt['raw_matches'],
        'public_players': receipt['public_players'], 'private_players': receipt['private_players'],
        'cutoff': CUTOFF.isoformat(), 'first': min(stamps.values()), 'last': max(stamps.values()),
        'overall': overall, 'maps': maps, 'performance': _performance(metric_data),
        'liwen_reference': _liwen_reference(),
    }
