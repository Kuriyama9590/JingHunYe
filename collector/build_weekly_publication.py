"""Build a cumulative weekly publication from retained, completed captures."""
import argparse
import collections
import hashlib
import json
import math
import sys
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

from PIL import Image

from assemble_live_results import assemble
from assemble_participant_snapshot import expand
from build_daily_posters import ROOT, SIZE, SAFE_BOX, load_art, percentage
from build_weekly_map_posters import draw_map, draw_overview
from board_player_usage import summarize_board_usage
from daily_roster_audit import audit_roster
from full_response_archive import iter_full_responses
from poster_visuals import Canvas, render, render_cover, douyin_preview
from preference_visuals import render_preferences
from supplemental_statistics import (
    METRICS, HUNTER_METRICS, _metric_report, _metric_value,
)
from supplemental_visuals import (
    render_hunter_pairs, render_survivor_metrics, render_hunter_metrics,
)
from import_snapshot import CST, prepare
from weekly_briefing import prepare_briefing, render_briefing


WEEKLY_PERFORMANCE_MINIMUM_PICKS = 100


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def relative(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


def battle_identity(battle):
    fields = ('hero_id', 'is_escaper', 'is_win', 'is_tie', 'is_ai')
    return (
        tuple(battle.get(k) for k in ('battle_id', 'match_type', 'original_match_type', 'game_start_time')),
        tuple(sorted((avatar, person.get('avatar_id'),
                      tuple(person.get('match_extra_info', {}).get(k) for k in fields))
                     for avatar, person in battle['player_info'].items())),
    )


def collect_sources(current, report_date, week_start=None):
    """Discover each retained complete run once, including the requested fresh run."""
    current = Path(current).resolve()
    sources = []
    for path in sorted((ROOT / 'capture/analysis').glob('*/rank_battles.json')):
        lists_path = path.parent / 'rank_lists.json'
        if not lists_path.exists():
            continue
        acceptance = path.parent / '采集验收.json'
        if week_start is not None:
            if not acceptance.is_file():
                continue
            receipt = load(acceptance)
            if not (receipt['passed'] and receipt['status'] in ('complete', 'archived_with_missing_details')
                    and week_start <= date.fromisoformat(receipt['collection_date']) <= report_date):
                continue
            if receipt['run_id'] != path.parent.name:
                raise ValueError('采集验收记录与批次目录不符')
        lists, details = load(lists_path), load(path)
        if lists.get('phase') != 'lists_complete' or details.get('phase') != 'details_complete':
            continue
        if lists.get('run_id') != details.get('run_id') or path.parent.name != lists['run_id']:
            raise ValueError('Collection identity differs from its retained directory')
        finished = datetime.fromtimestamp(details['finished_at'], CST)
        if finished.date() <= report_date:
            audit_roster(lists)
            requested = {bid for person in lists['players'].values()
                         for bid in person.get('ranked_battle_ids', [])}
            missing = requested - details['battles'].keys()
            if missing:
                # A legacy capture may already be archived with an explicit partial acceptance.
                report = load(acceptance) if acceptance.is_file() else {}
                if (report.get('run_id') == lists['run_id'] and report.get('passed') is True
                        and report.get('status') == 'archived_with_missing_details'
                        and set(report.get('missing_battle_ids', [])) == missing):
                    if week_start is None:
                        continue
                else:
                    raise ValueError('Completed capture has missing requested details: ' + lists['run_id'])
            sources.append((path.parent, lists, details))
    if not sources or current not in [entry[0] for entry in sources]:
        raise ValueError('The requested fresh collection is incomplete or unavailable')
    sources.sort(key=lambda entry: entry[2]['finished_at'])
    if sources[-1][0] != current or datetime.fromtimestamp(sources[-1][2]['finished_at'], CST).date() != report_date:
        raise ValueError('The fresh collection must be the latest run on the report date')
    return sources


def merge_sources(sources, destination, collection_week=False):
    names = load(ROOT / 'collector/data/role_names.json')
    raw, provenance = {}, []
    raw_rows = 0
    for directory, lists, details in sources:
        before = len(raw)
        for bid, battle in details['battles'].items():
            if bid in raw and battle_identity(raw[bid]) != battle_identity(battle):
                raise ValueError('Conflicting historical match identity: ' + bid)
            raw[bid] = battle
        raw_rows += len(details['battles'])
        files = {relative(directory / filename): digest(directory / filename)
                 for filename in ('rank_lists.json', 'rank_battles.json')}
        if collection_week:
            files[relative(directory / '采集验收.json')] = digest(directory / '采集验收.json')
        if details.get('full_response_storage'):
            archive = directory / 'rank_battles_full.jsonl'
            files[relative(archive)] = digest(archive)
        provenance.append({
            'run_id': lists['run_id'], 'started_at': lists['started_at'],
            'finished_at': details['finished_at'], 'raw_matches': len(details['battles']),
            'added_unique_matches': len(raw) - before,
            'files': files, 'full_fields_preserved': bool(details.get('full_response_storage')),
        })
    latest_lists = sources[-1][1]
    merged_lists = latest_lists
    run_id = latest_lists['run_id']
    merged_details = {
        'run_id': run_id, 'phase': 'details_complete',
        'finished_at': sources[-1][2]['finished_at'], 'battles': raw,
    }
    board = assemble(merged_lists, merged_details, names)
    source, _ = expand(board, merged_details, names)
    source.update(
        started_at=min(s[1]['started_at'] for s in sources),
        report_type='weekly_cumulative',
        scope=('本周各验收批次中有完整详情的有效对局按场去重，统计全部参赛者。' if collection_week else
               '历次完整采集与本次新采对局去重后统计全部参赛者'),
        source_provenance=provenance,
        deduplication={'raw_match_rows': raw_rows, 'unique_raw_matches': len(raw),
                       'duplicate_match_rows_removed': raw_rows - len(raw),
                       'match_key': 'battle_id', 'participant_key': ['battle_id', 'avatar_id'],
                       'overlapping_identity_conflicts': 0},
        board_analysis_scope={
            'membership_scope': 'all_collected_boards',
            'definition': '逐批绑定当时本阵营榜前300及其当批本人主页记录，跨批按玩家与对局去重。',
            'usage': '累计实际角色使用次数，1场即计。',
            'performance': '仅上述榜前本人同阵营记录，按字段有返回值的人次取均值。',
        },
        current_collection_coverage={
            'run_id': run_id,
            'unique_players': len(latest_lists['players']),
            'public_players': sum(p.get('history_status') == 'loaded' for p in latest_lists['players'].values()),
            'private_players': sum(p.get('reply_errcode') == 405 for p in latest_lists['players'].values()),
            'definition': '本次榜单及本次主页返回状态。',
        },
    )
    destination.mkdir(parents=True, exist_ok=True)
    baseline = ROOT / 'outputs/daily_images/2026-11-07/baseline_from_images.json'
    if baseline.exists() and not collection_week:
        reference = destination / '11月7日历史汇总参考.json'
        reference.write_bytes(baseline.read_bytes())
        source['historical_summary_references'] = [
            {'file': relative(reference), 'original_file': relative(baseline), 'sha256': digest(reference),
             'included_in_match_totals': False, 'reason': '保留图片汇总转录，缺少可去重的逐局明细'},
        ]
    path = destination / '周报全员发布原始汇总.json'
    path.write_text(json.dumps(source, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    return path, source, merged_lists


def summarize_weekly(source, lists, report_date):
    names, battles, records, meta = prepare(source)
    counts = collections.Counter((row[2], row[3]) for row in records)
    sides = {}
    for camp in ('hunter', 'survivor'):
        total = sum(n for (c, _), n in counts.items() if c == camp)
        roles = sorted((dict(hero_id=hero, name=names[c, hero], picks=n,
                             pick_rate_percent=percentage(n, total))
                        for (c, hero), n in counts.items() if c == camp), key=lambda r: (-r['picks'], r['hero_id']))
        previous, rank = None, 0
        for index, role in enumerate(roles, 1):
            if role['picks'] != previous:
                rank = index
            role['rank'], previous = rank, role['picks']
        sides[camp] = {'sample_picks': total, 'roles': roles}
    summary = {
        'schema_version': 1, 'report_type': 'weekly_cumulative',
        'run_id': source['run_id'], 'snapshot_date': report_date.isoformat(),
        'collection_started_at': datetime.fromtimestamp(source['started_at'], CST).isoformat(),
        'collected_at': meta['collected_at'], 'policy_version': meta['policy_version'],
        'scope': source['scope'], 'date_definition': '报告日期；综合历次保留的完整采集，按对局去重',
        'top_each': source['top_each'], 'leaderboard_players': meta['leaderboard_players'],
        'public_players': meta['public_players'], 'unavailable_players': meta['unavailable_players'],
        'match_count': len(battles), 'participant_picks': len(records),
        'battle_time_min': min(battles.values()), 'battle_time_max': max(battles.values()),
        'sides': sides, 'board_analysis_scope': source['board_analysis_scope'],
        'comparison': {'available': False, 'label': '累计去重样本'},
        'source_provenance': source['source_provenance'], 'deduplication': source['deduplication'],
        'historical_summary_references': source.get('historical_summary_references', []),
        'current_collection_coverage': source['current_collection_coverage'],
        'page_count': 10, 'template_version': 8, 'cover_layout': 'douyin_hero_v1',
        'issue_label': '周报', 'performance_comments': {'hunter': '', 'survivor': ''},
        'limitations': ['11月7日仅保留汇总转录，无法按对局去重，作为历史资料单独保留。',
                       '样本来自历次榜单公开主页，采集窗口与对局时间范围分别披露。'],
    }
    cover_manifest = ROOT / 'collector/data/cover_assets/manifest.json'
    summary['cover_art'] = {'manifest': relative(cover_manifest), 'manifest_sha256': digest(cover_manifest)}
    return summary, names, battles, records


def summarize_metrics(sources, names, battles, records, cohort_records=None, *, minimum_observed_picks=1):
    """Use each indexed full response once and disclose unavailable old fields."""
    retained = {}
    archive_sources = []
    metric_fields = tuple(definition['source_field'] for definition in [*METRICS.values(), *HUNTER_METRICS.values()])
    for directory, lists, details in sources:
        if not details.get('full_response_storage'):
            continue
        path = directory / 'rank_battles_full.jsonl'
        index, seen, line_count = details['full_response_index'], set(), 0
        if set(index) != set(details['battles']):
            raise ValueError('Full archive index does not cover its original compact responses')
        for number, line_hash, record in iter_full_responses(path, lists['run_id']):
            line_count += 1
            bid = record['battle_id']
            entry = index.get(bid)
            if entry is None:
                raise ValueError('Full archive contains an unrequested match')
            if number != entry['record_index']:
                continue
            if line_hash != entry['line_sha256']:
                raise ValueError('Full archive line hash differs')
            battle = record['battle']
            if battle_identity(battle) != battle_identity(details['battles'][bid]):
                raise ValueError('Full response differs from compact identity')
            seen.add(bid)
            if bid not in battles:
                continue
            people = {avatar: {key: extra[key] for key in metric_fields if key in extra}
                      for avatar, person in battle['player_info'].items()
                      for extra in [person.get('match_extra_info', {})]}
            if bid in retained and retained[bid] != people:
                raise ValueError('Historical full metric values conflict: ' + bid)
            retained[bid] = people
        if seen != set(index) or line_count != details['full_response_storage']['records']:
            raise ValueError('Full archive is incomplete')
        archive_sources.append({'file': relative(path), 'sha256': digest(path),
                                'indexed_matches': len(seen), 'retained_lines': line_count})
    metric_records = records if cohort_records is None else cohort_records
    sample_counts = {camp: collections.Counter(hero for _, _, c, hero, _ in metric_records if c == camp)
                     for camp in ('hunter', 'survivor')}
    values = {camp: {key: collections.defaultdict(collections.Counter) for key in definitions}
              for camp, definitions in [('hunter', HUNTER_METRICS), ('survivor', METRICS)]}
    pair_counts = collections.Counter()
    hunters = collections.defaultdict(list)
    for bid, avatar, camp, hero, outcome in records:
        if camp == 'hunter':
            hunters[bid].append(hero)
    for bid, avatar, camp, hero, outcome in metric_records:
        definitions = HUNTER_METRICS if camp == 'hunter' else METRICS
        extra = retained.get(bid, {}).get(avatar, {})
        for key, definition in definitions.items():
            totals, field = values[camp][key][hero], definition['source_field']
            if field not in extra:
                totals['missing_picks'] += 1
            elif extra[field] is None:
                totals['null_picks'] += 1
            else:
                totals['total'] += _metric_value(key, extra[field], definitions)
                totals['observed_picks'] += 1
    for heroes in hunters.values():
        pair_counts[tuple(sorted(heroes))] += 1
    pairs, previous, rank = [], None, 0
    for position, (heroes, count) in enumerate(sorted(pair_counts.items(), key=lambda item: (-item[1], item[0])), 1):
        if count != previous:
            rank = position
        pairs.append({'rank': rank, 'hero_ids': list(heroes), 'names': [names['hunter', hero] for hero in heroes],
                      'matches': count, 'match_rate_percent': percentage(count, len(battles))})
        previous = count
    result = {
        'metric_semantics_version': 'full-response-per-pick-v3', 'match_count': len(battles),
        'minimum_observed_picks': minimum_observed_picks,
        'full_field_matches': len(retained), 'basic_only_matches': len(battles) - len(retained),
        'full_field_coverage_percent': percentage(len(retained), len(battles)),
        'archive_provenance': archive_sources,
        'hunter_pairs': {'sample_matches': len(battles), 'pairs': pairs, 'top_three': pairs[:3]},
    }
    for camp, definitions in [('hunter', HUNTER_METRICS), ('survivor', METRICS)]:
        result[camp + '_metrics'] = {
            'scope': 'historical_board_players_own_camp' if cohort_records is not None else 'all_participants',
            'sample_picks': sum(sample_counts[camp].values()),
            'full_field_picks': sum(bid in retained for bid, _, c, _, _ in metric_records if c == camp),
            'metrics': {key: _metric_report(key, sample_counts[camp], names, values[camp][key], definitions, camp,
                                            minimum_observed_picks=minimum_observed_picks)
                        for key in definitions},
        }
    return result


def render_weekly_methodology(summary, font_path, bold_path):
    c = Canvas(font_path, bold_path)
    c.text(76, 145, '逃出惊魂夜 · 周报口径', 27, '#80e4c4', face='display')
    c.text(889, 145, summary['snapshot_date'].replace('-', '.'), 25, c.muted, True, 'rt')
    weekly_window = summary.get('collection_scope') == 'collection_week'
    c.headline(74, 207, '本周统计口径' if weekly_window else '累计样本说明', 75)
    start = datetime.fromisoformat(summary['collection_started_at'])
    end = datetime.fromisoformat(summary['collected_at'])
    first = datetime.fromisoformat(summary['battle_time_min'])
    last = datetime.fromisoformat(summary['battle_time_max'])
    metrics, usage = summary['supplemental_statistics'], summary['board_usage']
    minimum = metrics.get('minimum_observed_picks', 1)
    performance_title = (f'榜前表现单项有效记录须满 {minimum} 人次' if minimum > 1 else
                         '榜前表现按有返回值的人次平均')
    cards = [
        ('采集与对局分别标明', [
            f"{len(summary['source_provenance'])} 批已验收采集，采集于 {start:%m.%d}—{end:%m.%d %H:%M}。",
            f'实际样本对局{first:%Y.%m.%d}—{last:%Y.%m.%d}。',
            f"按对局去重，共{summary['match_count']:,}场、{summary['participant_picks']:,}人次。",
        ]),
        ('出场率与组合统计全部有效样本', [
            '出场率 = 角色人次 ÷ 本阵营人次，含榜外参赛者。',
            '同局重复角色逐人累计，追捕组合每场计一组。',
            '完整巅峰2v8，剔除AI、未知标记及不完整局。',
        ]),
        (performance_title, [
            ('逐批取榜前本人在本阵营的记录，按玩家与对局去重。' if weekly_window else
             '仅取历次榜前本人本阵营记录，按玩家与对局去重。'),
            f"有字段：追捕{metrics['hunter_metrics']['full_field_picks']:,}/{usage['hunter']['sample_picks']:,}人次；逃生{metrics['survivor_metrics']['full_field_picks']:,}/{usage['survivor']['sample_picks']:,}人次。",
            '按有数值的出场人次求均值，计入零值。牵制单位待核实。',
        ]),
        ('榜前使用量按实际出场累计', [
            '逐批采用当时两榜前300，合并本人同阵营有效记录。',
            '1场即计，玩家与对局去重；同一玩家不同对局分别累计。',
            f"追捕{usage['hunter']['sample_picks']:,}人次、{usage['hunter']['players_with_samples']}人；逃生{usage['survivor']['sample_picks']:,}人次、{usage['survivor']['players_with_samples']}人。",
        ]),
    ]
    for index, (title, lines) in enumerate(cards):
        y = 320 + index * 195
        c.panel((73, y, 892, y + 178), style=('paper', 'wood', 'ghost', 'brass')[index])
        c.text(94, y + 18, title, 30, c.ink, True)
        for line_index, line in enumerate(lines):
            c.text(96, y + 65 + line_index * 32, line, 24, c.muted, max_width=772)
    footnote = (summary['limitations'][0] if weekly_window else '历史汇总图片另存溯源，缺少逐局数据的日期不加入去重总数。')
    c.text(79, 1112, footnote, 22, c.muted, max_width=808)
    detail = ('地图胜率按局计算，选角占比按本图榜前追捕人次计算。' if weekly_window
              else '近期公开样本覆盖上述时间范围，按本页口径理解周报。')
    c.text(79, 1150, detail, 23, c.ink, True, max_width=808)
    c.footer(summary, summary['page_count'], '#80e4c4', page_is_absolute=True)
    return c.image


def verify_summary(summary, records):
    """Reconcile rendered numbers to deduplicated participant records."""
    unique = {(row[0], row[1]) for row in records}
    if len(unique) != len(records) or len(records) != summary['match_count'] * 10:
        raise ValueError('Participant deduplication or complete-match count differs')
    for camp, multiplier in [('hunter', 2), ('survivor', 8)]:
        side = summary['sides'][camp]
        expected = collections.Counter(hero for _, _, c, hero, _ in records if c == camp)
        if ({r['hero_id']: r['picks'] for r in side['roles']} != expected or
                side['sample_picks'] != summary['match_count'] * multiplier):
            raise ValueError('Weekly role totals differ from participant records')
        for role in side['roles']:
            if role['pick_rate_percent'] != percentage(role['picks'], side['sample_picks']):
                raise ValueError('Weekly role percentage differs')
    if sum(p['matches'] for p in summary['supplemental_statistics']['hunter_pairs']['pairs']) != summary['match_count']:
        raise ValueError('Weekly pair counts differ')
    return {'passed': True, 'unique_effective_matches': summary['match_count'],
            'unique_participant_records': len(unique), 'role_counts_verified': True,
            'pair_counts_verified': True, 'source_batches': len(summary['source_provenance']),
            'overlapping_identity_conflicts': 0}


def build(current, report_date, output=None, briefing=None, cover_manifest=None, map_chapter=None):
    maps = load(map_chapter) if map_chapter else None
    week_start = report_date - timedelta(days=report_date.weekday()) if maps else None
    sources = collect_sources(current, report_date, week_start)
    if maps and (maps['as_of'] != report_date.isoformat() or maps['week_start'] != week_start.isoformat()
                 or [s['batch'] for s in maps['sources']] != [s[1]['run_id'] for s in sources]):
        raise ValueError('地图专题与本期采集窗口或批次不一致')
    briefing = prepare_briefing(sources, load(ROOT / 'collector/data/role_names.json'), briefing)
    count_label = '十五图' if maps else '十图'
    output = Path(output or ROOT / 'outputs/weekly_images' / report_date.isoformat() /
                  (sources[-1][1]['run_id'] + '_周报' + count_label + ('_地图专题' if maps else '_榜前使用量版')))
    path, source, lists = merge_sources(sources, output / '数据归档', collection_week=bool(maps))
    summary, names, battles, records = summarize_weekly(source, lists, report_date)
    usage, board_records = summarize_board_usage(sources, records, load(ROOT / 'collector/data/role_names.json'))
    board_archive = output / '数据归档/历次榜前本人有效记录.json'
    board_archive.write_text(json.dumps({'semantics_version': usage['semantics_version'],
        'records': [dict(battle_id=bid, avatar_id=avatar, camp=camp, hero_id=hero, outcome=outcome)
                    for bid, avatar, camp, hero, outcome in board_records]}, ensure_ascii=False, indent=2), encoding='utf-8')
    usage['sample_records_file'], usage['sample_records_sha256'] = relative(board_archive), digest(board_archive)
    summary['board_usage'] = usage
    if maps:
        missing = sum(s['unavailable_details'] for s in maps['sources'])
        if (maps['overall']['games'] != summary['match_count'] or
                maps['board_hunter_sample']['picks'] != usage['hunter']['sample_picks']):
            raise ValueError('地图与总榜的有效对局或榜前选角数不符')
        summary.update(collection_scope='collection_week', week_start=week_start.isoformat(),
                       page_count=15, date_definition='按本周采集日期纳入各验收批次，保留较早开局的有效对局。',
                       comparison={'available': False, 'label': '本周去重样本'},
                       limitations=[f'本周采集缺 {missing} 条对局详情，仅计有完整记录的有效局。',
                                    '样本来自榜前玩家的公开战绩。'])
        summary['map_chapter'] = {k: v for k, v in maps.items() if k != 'images'}
        summary['map_chapter']['approved_source'] = relative(map_chapter)
        summary['map_chapter']['approved_sha256'] = digest(map_chapter)
    source['board_analysis_scope']['sample_records_file'] = relative(board_archive)
    source['board_analysis_scope']['sample_records_sha256'] = digest(board_archive)
    path.write_text(json.dumps(source, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    summary['briefing'] = briefing
    summary['supplemental_statistics'] = summarize_metrics(
        sources, names, battles, records, board_records, minimum_observed_picks=WEEKLY_PERFORMANCE_MINIMUM_PICKS)
    summary['performance_comments'] = {
        camp: f"每个角色单项有效记录满 {WEEKLY_PERFORMANCE_MINIMUM_PICKS} 人次才参评"
        for camp in ('hunter', 'survivor')
    }
    if cover_manifest is not None:
        cover_manifest = Path(cover_manifest).resolve()
        summary['cover_art'] = {'manifest': relative(cover_manifest), 'manifest_sha256': digest(cover_manifest)}
    selected_cover = ROOT / summary['cover_art']['manifest']
    cover_metadata = load(selected_cover)
    summary['cover_art'].update(
        artwork_file=relative(selected_cover.parent / cover_metadata['file']),
        artwork_sha256=cover_metadata['sha256'],
        reference_keys=cover_metadata['reference_keys'],
    )
    summary['source_file'], summary['source_sha256'] = relative(path), digest(path)
    summary['layout'] = {'aspect_ratio': '3:4', 'size': list(SIZE), 'safe_box': list(SAFE_BOX)}
    report = verify_summary(summary, records)
    font = ROOT / 'collector/data/poster_fonts/NotoSansSC-VF.ttf'
    art = load_art(summary)
    images = {
        '封面': render_cover(summary, font, font, art),
        '本周信息速览': render_briefing(summary, font, font, art),
        '追捕出场率': render(summary, 'hunter', font, font, art),
        '逃生出场率': render(summary, 'survivor', font, font, art),
        '追捕组合': render_hunter_pairs(summary, font, font, art),
        '逃生表现': render_survivor_metrics(summary, font, font, art),
        '追捕表现': render_hunter_metrics(summary, font, font, art),
        '榜前追捕使用量': render_preferences(summary, 'hunter', font, font, art),
        '榜前逃生使用量': render_preferences(summary, 'survivor', font, font, art),
    }
    if maps:
        images['总体追逃胜率'] = draw_overview(maps, page=10, page_count=15)
        for position, entry in enumerate(maps['maps'], 11):
            images[entry['name']] = draw_map(maps, entry, position, art, page_count=15)
    images['统计口径说明'] = render_weekly_methodology(summary, font, font)
    summary['images'] = []
    for index, (label, image) in enumerate(images.items(), 1):
        filename = f'{index:02}_{label}_{report_date.isoformat()}.png'
        image.save(output / filename, optimize=True, dpi=(144, 144))
        with Image.open(output / filename) as check:
            check.verify()
        summary['images'].append({'name': filename, 'size': list(SIZE),
                                  'sha256': digest(output / filename),
                                  'critical_elements_checked': len(image.info['critical_bounds']),
                                  'briefing_checks': image.info.get('briefing_checks', []),
                                  'usage_layout_checks': image.info.get('usage_layout_checks', []),
                                  'usage_visible_roles': image.info.get('usage_visible_roles', []),
                                  'cover_character_checks': image.info.get('cover_character_checks', [])})
    cols, tile_width = (3, 360) if maps else (2, 540)
    tile_height = tile_width * 4 // 3
    overview = Image.new('RGB', (cols * tile_width, tile_height * math.ceil(len(images) / cols)), '#081017')
    for index, image in enumerate(images.values()):
        overview.paste(image.resize((tile_width, tile_height), Image.Resampling.LANCZOS),
                       (index % cols * tile_width, index // cols * tile_height))
    overview.save(output / f'周报{count_label}总览.jpg', quality=94)
    douyin_preview(images['逃生出场率'], font, font, True).save(output / '安全区域校对.jpg', quality=94)
    metrics, usage = summary['supplemental_statistics'], summary['board_usage']
    performance_rule = ("表现之最按角色、按单项评选。只计榜前玩家本人在该项有数值的出场记录，"
                        f"满 {metrics['minimum_observed_picks']} 人次才参评。")
    caption = (
        f"{report_date:%m月%d日}惊魂夜巅峰排行榜周报\n\n"
        f"综合{len(sources)}批保留的完整采集，采集窗口{summary['collection_started_at']}至{summary['collected_at']}。\n"
        f"实际样本对局{summary['battle_time_min']}至{summary['battle_time_max']}。\n"
        f"跨批按对局ID去重后{summary['match_count']:,}场有效巅峰2v8对局，统计全部参赛者。\n"
        f"追捕{summary['sides']['hunter']['sample_picks']:,}人次，逃生{summary['sides']['survivor']['sample_picks']:,}人次。\n"
        '同局重复角色逐人累计，剔除AI、未知标记及不完整局；追捕组合每场计一组。\n'
        f"榜前使用量与表现采用历次{len(sources)}批各阵营当时前300玩家及其当批本人主页返回记录。\n"
        '保留本人本阵营有效记录，跨批按玩家ID与对局ID去重；1场即计，累计实际使用次数。\n'
        f"历次名单并集为追捕{usage['hunter']['board_players']}人、逃生{usage['survivor']['board_players']}人。\n"
        f"有效追捕{usage['hunter']['sample_picks']:,}人次、{usage['hunter']['players_with_samples']}人；逃生{usage['survivor']['sample_picks']:,}人次、{usage['survivor']['players_with_samples']}人。\n"
        '使用占比 = 该角色实际使用次数 ÷ 本阵营榜前本人有效出场次数。\n'
        f"榜前表现有完整字段的追捕{metrics['hunter_metrics']['full_field_picks']:,}人次、逃生{metrics['survivor_metrics']['full_field_picks']:,}人次。\n"
        f"{performance_rule}\n"
        '各角色表现仅取上述榜前本人记录，按有返回值的人次平均，包含零值，缺失和null不补零；牵制沿用原始值，单位待确认。\n'
        '11月7日仅保留图片汇总转录，独立保留为溯源材料，逐局总数只包含可核验记录。\n'
        '周报汇总历次采得的近期公开样本，具体采集窗口与对局范围见上文。\n'
    )
    caption += '\n本周信息速览\n'
    for key, title in [('data_changes', '本周数据主要变化'), ('game_updates', '游戏更新信息'), ('personal', '我的一些信息')]:
        section = briefing[key]
        caption += title + '\n'
        if section.get('subtitle'):
            caption += section['subtitle'] + '\n'
        caption += '\n'.join(section['lines']) + '\n'
        for item in section.get('news', []):
            if item.get('source_url'):
                caption += item.get('source_name', '消息来源') + ' ' + item['source_url'] + '\n'
    if maps:
        results = maps['overall']
        caption = (
            f"{report_date:%m月%d日}｜惊魂夜巅峰周榜\n\n"
            f"{len(sources)} 批公开战绩、{results['games']:,} 场有效巅峰 2v8。追捕胜 {results['hunter_win']['percent']}%，"
            f"平局 {results['draw']['percent']}%，逃生胜 {results['escape_win']['percent']}%。\n\n"
            f"本期新增四张地图的榜前追捕选角前五，共 {usage['hunter']['sample_picks']:,} 次有效选角。"
            "第 10 页看总体胜率，第 11–14 页看马戏团、火车站、码头和不夜楼。\n"
            "全场出场率按参赛人次计算。榜前选角只计当批榜前 300 名本人在对应阵营的公开记录，同人同局只计一次。\n\n"
            f"{performance_rule}\n\n"
            f"采集于 {datetime.fromisoformat(summary['collection_started_at']):%m.%d}–{datetime.fromisoformat(summary['collected_at']):%m.%d}，"
            f"样本开局于 {datetime.fromisoformat(summary['battle_time_min']):%m.%d}–{datetime.fromisoformat(summary['battle_time_max']):%m.%d}。"
            + summary['limitations'][0] + "\n\n" + '\n'.join(briefing['game_updates']['lines'])
            + "\n\n#蛋仔派对 #逃出惊魂夜 #惊魂夜巅峰周榜\n")
    (output / '发布配文.txt').write_text(caption, encoding='utf-8')
    (output / '图片数据与口径.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    (output / '数据独立复核.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    package = output / f'抖音周报{count_label}发布包_{report_date.isoformat()}.zip'
    with zipfile.ZipFile(package, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for filename in [r['name'] for r in summary['images']] + ['发布配文.txt']:
            archive.write(output / filename, filename)
    return {'output': str(output), 'package': str(package), **report}


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--current-directory', type=Path, required=True)
    parser.add_argument('--date', type=date.fromisoformat, required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--briefing', type=Path, required=True, help='核实后的游戏更新与个人信息JSON')
    parser.add_argument('--cover-manifest', type=Path, help='本期新封面素材清单，默认使用原封面清单')
    parser.add_argument('--map-chapter', type=Path, help='本周已确认的地图专题数据与口径 JSON')
    args = parser.parse_args()
    print(json.dumps(build(args.current_directory, args.date, args.output, load(args.briefing),
                           args.cover_manifest, args.map_chapter), ensure_ascii=False))
