"""Validate and archive one daily collection, independently of the emulator."""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from analyze_full_response_fields import analyze
from assemble_live_results import assemble
from assemble_participant_snapshot import CST, expand
from collection_resume import plan_rank_resume
from daily_roster_audit import audit_roster

ROOT = Path(__file__).resolve().parent.parent
ANALYSIS = ROOT / 'capture/analysis'
PENDING = ROOT / 'capture/pending'
ACCEPTANCE = '采集验收.json'
MANIFEST = '归档文件校验.json'
SUMMARY = '审查摘要.md'
FILES = (
    'job.json', 'rank_lists.json', 'rank_battles.json', 'rank_battles_full.jsonl',
    '每日榜单核验.json', '全字段覆盖与校验.json', '原始汇总.json', '全员发布原始汇总.json',
    '全员统计.json', 'screen_response_comparison.json', 'open_board_cache.json',
    'open_panel_audit.json', 'runtime_cleanup.json', ACCEPTANCE,
)


def valid_run_id(run_id):
    return re.fullmatch(r'\d{8}_\d{6}', run_id) is not None


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save_json(path, data):
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('w', encoding='utf-8') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
    temporary.replace(path)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def completed_runs():
    for path in sorted(ANALYSIS.glob('*/' + ACCEPTANCE), reverse=True):
        if valid_run_id(path.parent.name) and (path.parent / MANIFEST).is_file():
            report = load(path)
            if report.get('status') == 'complete' and report.get('passed') is True:
                yield path.parent


def audit_profiles(lists, run_id):
    audit = audit_roster(lists)
    if audit['top_each'] != 300 or audit['run_id'] != run_id:
        raise ValueError('榜单必须来自同批追捕、逃生两榜各前 300 名')
    return audit, plan_rank_resume(lists, run_id)


def coverage(lists, details, run_id):
    audit, profiles = audit_profiles(lists, run_id)
    if profiles['todo']:
        raise ValueError(f"仍有 {len(profiles['todo'])} 份主页战绩状态或全字段响应未确认")
    if details['run_id'] != run_id or details['phase'] != 'details_complete':
        raise ValueError('对局详情与榜单批次不一致或尚未完成')
    public = profiles['retained_loaded']
    requested = {bid for avatar in public for bid in lists['players'][avatar]['ranked_battle_ids']}
    retained = set(details['battles'])
    if (not requested or retained - requested or len(requested) != details['unique_match_ids']
            or len(details['batches']) != details['planned_batches']):
        raise ValueError('请求和归档的对局详情范围不一致')
    missing = requested - retained
    if missing:
        checks = [event for event in details['events'] if event['type'] == 'individual_missing_detail_check']
        if (not details.get('missing_retry_performed') or not details.get('individual_missing_check_performed')
                or len(checks) != 1):
            raise ValueError('缺失对局尚未完成有界补查')
        count = checks[0]['request_count']
        if not 0 < count <= len(details['batches']):
            raise ValueError('逐场补查次数无效')
        individual = details['batches'][-count:]
        if (any(batch['requested'] != 1 or batch['returned'] not in (0, 1) or
                len(batch['missing_ids']) != 1 - batch['returned'] for batch in individual)
                or {bid for batch in individual for bid in batch['missing_ids']} != missing):
            raise ValueError('逐场补查记录与缺失对局不一致')
    return audit, profiles, requested, retained, sorted(missing)


def check_baseline(lists, job, record):
    if (job['run_id'] != lists['run_id'] or record['run_id'] != lists['run_id']
            or job['top_each'] != 300 or job['force_refresh'] is not True):
        raise ValueError('榜单基准或强制刷新配置与批次不一致')
    counts = {}
    for kind, expected in job['screen_baseline'].items():
        actual = {row['rank']: row for row in lists['ranks'][kind]}
        for reference in expected:
            row = actual[reference['rank']]
            avatar = row.get('key') or row.get('avatar_info', {}).get('eid')
            if avatar != reference['avatar_id'] or row['score'] != reference['score']:
                raise ValueError(f"榜单 {kind} 第 {reference['rank']} 名与打开页面的基准不一致")
        counts[kind] = len(expected)
    if counts != record['baseline_rows'] or not sum(counts.values()):
        raise ValueError('缺少可核对的全服榜基准')
    return {**record, 'passed': True, 'matched_rows': sum(counts.values())}


def verify_runtime(directory, run_id):
    runtime = load(directory / 'runtime_cleanup.json')
    if (runtime['run_id'] != run_id or not runtime['game_connected'] or not runtime['bridge_service_stopped']
            or not runtime['forward_removed']):
        raise ValueError('缺少本批运行环境清理凭据')
    if ('adb_permissions_restored' in runtime and
            (runtime['adb_permissions_restored'] is not True
             or runtime['adb_uid_before'] not in (0, 2000)
             or runtime['adb_uid_before'] != runtime['adb_uid_after'])):
        raise ValueError('ADB 权限恢复核验未通过')
    ranked, details = (runtime['collectors'][stage] for stage in ('lists', 'battles'))
    if (ranked['active'] or details['active'] or not ranked['history_hook_restored']
            or ranked['phase'] != 'lists_complete' or details['phase'] != 'details_complete'):
        raise ValueError('采集器退出状态或回调恢复核验未通过')


def derive(directory, lists, details, audit, profiles, requested, retained, missing, full, baseline):
    names = load(ROOT / 'collector/data/role_names.json')
    board = assemble(lists, details, names)
    source, stats = expand(board, details, names)
    if board['normalization_checks'] or source['normalization_checks']:
        raise ValueError('原始样本归一化检查发现异常')
    source['detail_collection_coverage'] = {
        'requested_unique_match_ids': len(requested), 'retained_details': len(retained),
        'coverage_complete': not missing, 'missing_battle_ids': missing,
    }
    effective = [row['battle_time_cst'] for row in stats['matches'] if row['hunter_included']]
    count = len(effective)
    if (not count or len(stats['participants']) != 10 * count
            or stats['totals'] != {'hunter': 2 * count, 'survivor': 8 * count}):
        raise ValueError('有效对局与两阵营人次无法对账')
    started_at, finished_at = lists['started_at'], details['finished_at']
    if finished_at < started_at:
        raise ValueError('采集完成时间早于开始时间')
    report = {
        'run_id': directory.name, 'collection_date': audit['collection_date'], 'passed': True,
        'status': 'archived_with_missing_details' if missing else 'complete',
        'detail_coverage_complete': not missing, 'purpose': 'daily_capture_for_weekly_report',
        'started_at_beijing': datetime.fromtimestamp(started_at, CST).isoformat(),
        'finished_at_beijing': datetime.fromtimestamp(finished_at, CST).isoformat(),
        'leaderboards': {'hunter': 300, 'survivor': 300}, 'unique_players': audit['unique_players'],
        'public_players': len(profiles['retained_loaded']),
        'private_players': len(profiles['retained_private']), 'unresolved_profiles': 0,
        'full_public_history_responses': len(profiles['retained_loaded']),
        'native_page_events': audit['native_page_event_count'], 'baseline_matched_rows': baseline['matched_rows'],
        'requested_match_ids': len(requested), 'raw_matches': len(retained), 'missing_match_details': len(missing),
        'missing_battle_ids': missing, 'raw_player_records': full['player_records'],
        'full_field_paths': full['field_paths'], 'valid_matches': count, 'participant_picks': len(stats['participants']),
        'camp_picks': stats['totals'], 'roles': len(stats['role_totals']),
        'sample_battle_time_min': min(effective), 'sample_battle_time_max': max(effective),
        'runtime_cleanup_verified': True,
        'weekly_deduplication_keys': {'match': 'battle_id', 'participant': ['battle_id', 'avatar_id']},
    }
    return report, board, source, stats


def summary(report, audit):
    picks = report['camp_picks']
    partial = not report['detail_coverage_complete']
    lines = [
        f"# 每日数据审查 · {report['collection_date']}", '',
        f"批次 {report['run_id']}。{'详情有缺失，待审查' if partial else '自动验收通过，待审查'}。", '',
        '| 项目 | 本批结果 |', '| --- | --- |',
        f"| 榜单 | 追捕、逃生各 300 名，原生分页 {report['native_page_events']} 次，页面基准 {report['baseline_matched_rows']} 条 |",
        f"| 主页战绩 | {report['unique_players']} 人，公开 {report['public_players']} 人，405 未公开 {report['private_players']} 人 |",
        f"| 原始详情 | {report['raw_matches']:,} / {report['requested_match_ids']:,} 场，缺失 {report['missing_match_details']} 场 |",
        f"| 统计样本 | {report['valid_matches']:,} 场，追捕 {picks['hunter']:,} 人次，逃生 {picks['survivor']:,} 人次，共 {report['roles']} 个角色 |",
        f"| 全字段归档 | {report['raw_player_records']:,} 条玩家记录，{report['full_field_paths']} 个字段路径 |",
        f"| 采集时间（北京时间） | {report['started_at_beijing']} 至 {report['finished_at_beijing']} |",
        f"| 样本开局时间（北京时间） | {report['sample_battle_time_min']} 至 {report['sample_battle_time_max']} |",
        '',
    ]
    if audit['comparison']['available']:
        prior = audit['comparison']
        h, s = (prior['sides'][side] for side in ('hunter', 'survivor'))
        overlap = report['previous_capture_overlap']
        lines.extend([
            f"对比 {prior['previous_run_id']}，追捕新进 {h['new_count']} 人、退出 {h['exited_count']} 人，"
            f"逃生新进 {s['new_count']} 人、退出 {s['exited_count']} 人。"
            f"原始详情重叠 {overlap['overlapping_raw_matches']:,} 场，本批新增 {overlap['new_raw_matches']:,} 场。",
            '',
        ])
    if partial:
        lines.extend(['逐场补查后接口仍未返回部分对局详情。缺失 ID 及数量见采集验收记录。本批保存在待处理目录。', ''])
    lines.extend([
        '审查时核对两榜分页覆盖、公开主页与对局详情分母、缺失字段及有效样本变化。'
        '周报按对局 ID 去重，参战记录按对局 ID 与玩家 ID 去重。每日数据是榜内公开主页最近可查样本。',
        '',
        '[采集验收](采集验收.json) · [榜单核验](每日榜单核验.json) · [字段覆盖](全字段覆盖与校验.json)'
        ' · [全员统计](全员统计.json) · [归档校验](归档文件校验.json)', '',
    ])
    return '\n'.join(lines)


def archive(directory, previous=None):
    run_id = directory.name
    lists, details = (load(directory / name) for name in ('rank_lists.json', 'rank_battles.json'))
    audit, profiles, requested, retained, missing = coverage(lists, details, run_id)
    verify_runtime(directory, run_id)
    comparison_file = directory / 'screen_response_comparison.json'
    baseline = check_baseline(lists, load(directory / 'job.json'), load(comparison_file))
    full = analyze(directory)
    overlap = None
    if previous:
        prior = previous / 'rank_lists.json'
        audit = audit_roster(lists, previous=load(prior))
        audit['comparison'].update(previous_roster_file=prior.relative_to(ROOT).as_posix(),
                                   previous_roster_sha256=digest(prior))
        prior_ids = set(load(previous / 'rank_battles.json')['battles'])
        overlap = {'previous_run': previous.name, 'overlapping_raw_matches': len(retained & prior_ids),
                   'new_raw_matches': len(retained - prior_ids)}
    report, board, source, stats = derive(
        directory, lists, details, audit, profiles, requested, retained, missing, full, baseline)
    report.update(previous_capture_overlap=overlap, archived_at_beijing=datetime.now(CST).isoformat())
    audit_file = directory / '每日榜单核验.json'
    save_json(audit_file, audit)
    save_json(comparison_file, baseline)
    source['daily_roster_audit'] = {'file': audit_file.name, 'sha256': digest(audit_file)}
    source['full_response_archive'] = {key: full[key] for key in
                                       ('file', 'sha256', 'unique_battles', 'player_records', 'field_paths')}
    source['rank_screen_baseline_sha256'] = digest(comparison_file)
    for name, value in (('原始汇总.json', board), ('全员发布原始汇总.json', source), ('全员统计.json', stats),
                        (ACCEPTANCE, report)):
        save_json(directory / name, value)
    (directory / SUMMARY).write_text(summary(report, audit), encoding='utf-8')
    save_json(directory / MANIFEST, {'run_id': run_id, 'algorithm': 'sha256',
                                     'files': {name: {'bytes': (directory / name).stat().st_size,
                                                      'sha256': full['sha256'] if name == full['file']
                                                      else digest(directory / name)}
                                               for name in (*FILES, SUMMARY)}})
    return report


def verify_archive(directory):
    """Rehash the bundle and recompute its key counts from raw inputs without writes."""
    run_id = directory.name
    manifest = load(directory / MANIFEST)
    if (manifest['run_id'] != run_id or manifest['algorithm'] != 'sha256'
            or not set(FILES).issubset(manifest['files'])):
        raise ValueError('归档文件校验清单不完整或属于其他批次')
    for name, expected in manifest['files'].items():
        if Path(name).name != name or ':' in name:
            raise ValueError('归档清单含非法文件名')
        path = directory / name
        if path.stat().st_size != expected['bytes'] or digest(path) != expected['sha256']:
            raise ValueError('归档文件校验失败 ' + name)
    lists, details = (load(directory / name) for name in ('rank_lists.json', 'rank_battles.json'))
    audit, profiles, requested, retained, missing = coverage(lists, details, run_id)
    verify_runtime(directory, run_id)
    baseline = check_baseline(lists, load(directory / 'job.json'), load(directory / 'screen_response_comparison.json'))
    full = analyze(directory, write_report=False)
    recomputed, _, _, _ = derive(
        directory, lists, details, audit, profiles, requested, retained, missing, full, baseline)
    report = load(directory / ACCEPTANCE)
    if any(report.get(key) != value for key, value in recomputed.items()):
        raise ValueError('封存的采集验收与原始数据复算结果不一致')
    return report
