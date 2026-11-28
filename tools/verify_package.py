"""Verify extracted package files using only the Python standard library."""
import hashlib
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent


def publication_names(summary):
    """Derive issue filenames from its authoritative image manifest."""
    images = summary.get('images')
    if not isinstance(images, list) or not images:
        raise ValueError('图片清单缺失')
    count = len(images)
    label = {4: '四图', 6: '六图', 8: '八图', 9: '九图'}.get(count, f'{count}图')
    return {
        'image_count': count,
        'label': label,
        'overview': label + '总览.jpg',
        'package': f"抖音{label}发布包_{summary['snapshot_date']}.zip",
    }


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def verify(root=ROOT):
    failures, total = [], 0
    for line in (root / '文件清单.sha256').read_text(encoding='utf-8').splitlines():
        expected, name = line.split('  ', 1)
        relative = PurePosixPath(name)
        path = (root / name).resolve()
        if relative.is_absolute() or not path.is_relative_to(root.resolve()):
            raise ValueError('校验清单中存在无效路径')
        total += 1
        if not path.is_file() or sha256(path) != expected:
            failures.append(name)
    if failures:
        raise ValueError('以下文件缺失或已改动：\n' + '\n'.join(failures))
    print(f'校验通过：{total} 个文件完整。')
    return total


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    verify()
