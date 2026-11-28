"""Rebuild the archived issue offline, preserving its original date and files."""
import argparse
import json
import sys
import zipfile
from datetime import date
from pathlib import Path

from verify_package import publication_names

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'collector'))
from build_daily_posters import render_summary


def project_path(value):
    path = (ROOT / value).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError('归档路径必须在工具包目录内')
    return path


def reproduce(output=None):
    latest = json.loads((ROOT / 'outputs/daily_images/latest_publication.json').read_text(encoding='utf-8'))
    source = project_path(latest['output'])
    archived = json.loads((source / '图片数据与口径.json').read_text(encoding='utf-8'))
    if (latest.get('independently_verified') is not True or archived['run_id'] != latest['run_id']
            or archived['snapshot_date'] != latest['snapshot_date']):
        raise ValueError('已发布的日榜汇总与目录索引不一致')
    stamp = date.fromisoformat(latest['snapshot_date'])
    output = Path(output or ROOT / 'outputs/reproduced' / stamp.isoformat() / latest['run_id']).resolve()
    if output == source:
        raise ValueError('请将复现结果写入单独的目录')
    expected_names = [item['name'] for item in archived['images']]
    output, summary = render_summary(archived, output)
    if [item['name'] for item in summary['images']] != expected_names:
        raise ValueError('重出的页数或文件名与发布清单不一致')
    issue = publication_names(summary)
    package = output / issue['package']
    with zipfile.ZipFile(package, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name in [item['name'] for item in summary['images']] + ['发布配文.txt']:
            archive.write(output / name, arcname=name)
    print(json.dumps({'output': str(output), 'package': str(package),
                      'collection_date': stamp.isoformat(),
                      'image_count': issue['image_count']},
                     ensure_ascii=False))
    return output


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    reproduce(args.output)
