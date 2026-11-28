"""Build and verify the daily publication after a completed collection."""
import argparse
import hashlib
import json
import zipfile
from datetime import date
from pathlib import Path

from assemble_live_results import assemble as assemble_board
from assemble_participant_snapshot import expand
from build_daily_posters import ROOT, build
from verify_daily_publication import verify
from daily_roster_audit import audit_roster


def finalize(directory):
    directory = Path(directory).resolve()
    if not directory.is_relative_to(ROOT / 'capture/analysis'):
        raise ValueError('Expected a collection directory inside this project')
    load = lambda path: json.loads(path.read_text(encoding='utf-8'))
    lists, details = load(directory / 'rank_lists.json'), load(directory / 'rank_battles.json')
    audit_path = directory / '每日榜单核验.json'
    previous_path = None
    if audit_path.exists():
        prior = load(audit_path).get('comparison', {}).get('previous_roster_file')
        if prior:
            previous_path = (ROOT / prior).resolve()
    latest_pointer = ROOT / 'outputs/daily_images/latest_publication.json'
    if previous_path is None and latest_pointer.exists():
        latest_entry = load(latest_pointer)
        if latest_entry.get('run_id', '')[:8] < lists['run_id'][:8]:
            previous_path = (ROOT / latest_entry['source']).resolve().parent / 'rank_lists.json'
    if previous_path is not None and (not previous_path.is_relative_to(ROOT / 'capture/analysis') or
                                      not previous_path.is_file()):
        raise ValueError('Previous daily roster reference is unavailable')
    roster_report = audit_roster(lists, previous=load(previous_path) if previous_path else None)
    if previous_path:
        roster_report['comparison'].update(previous_roster_file=previous_path.relative_to(ROOT).as_posix(),
            previous_roster_sha256=hashlib.sha256(previous_path.read_bytes()).hexdigest())
    audit_path.write_text(json.dumps(roster_report, ensure_ascii=False, indent=2), encoding='utf-8')
    names = load(ROOT / 'collector/data/role_names.json')
    board = assemble_board(lists, details, names)
    source, stats = expand(board, details, names)
    if source['normalization_checks']:
        raise ValueError('Raw match validation is not clean')
    source['daily_roster_audit'] = {'file': audit_path.name,
        'sha256': hashlib.sha256(audit_path.read_bytes()).hexdigest()}
    if details.get('full_response_storage'):
        from analyze_full_response_fields import analyze
        full = analyze(directory)
        source['full_response_archive'] = {key: full[key] for key in
            ('file', 'sha256', 'unique_battles', 'player_records', 'field_paths')}
    source['rank_screen_baseline_sha256'] = hashlib.sha256(
        (directory / 'screen_response_comparison.json').read_bytes()).hexdigest()
    for name, value in [('原始汇总.json', board), ('全员发布原始汇总.json', source), ('全员统计.json', stats)]:
        (directory / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    run_id = lists['run_id']
    stamp = date(int(run_id[:4]), int(run_id[4:6]), int(run_id[6:8]))
    output, summary = build(directory / '全员发布原始汇总.json', stamp)
    report = verify(directory, output)
    (output / '数据独立复核.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    label = {4:'四图',6:'六图',8:'八图',9:'九图'}[len(summary['images'])]
    package = output / ('抖音' + label + '发布包_' + stamp.isoformat() + '.zip')
    with zipfile.ZipFile(package, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name in [item['name'] for item in summary['images']] + ['发布配文.txt']:
            archive.write(output / name, arcname=name)
    result = {'output': str(output), 'package': str(package), **report}
    (directory / 'publication_result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    latest = ROOT / 'outputs/daily_images/latest_publication.json'
    temporary = latest.with_suffix('.tmp')
    temporary.write_text(json.dumps({'run_id': run_id, 'snapshot_date': stamp.isoformat(),
        'source': (directory / '全员发布原始汇总.json').relative_to(ROOT).as_posix(),
        'source_sha256': summary['source_sha256'], 'output': output.relative_to(ROOT).as_posix(),
        'independently_verified': True}, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(latest)
    print(json.dumps(result, ensure_ascii=True))
    return output, summary, report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args()
    finalize(args.directory)
