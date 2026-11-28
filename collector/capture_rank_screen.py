"""Read an Android leaderboard screen, optionally after one observed action."""
import argparse
import datetime
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('name')
parser.add_argument('--adb', default=os.environ.get('CODEX_ADB_PATH', 'adb'), help='ADB 可执行文件路径')
parser.add_argument('--serial', default=os.environ.get('CODEX_ANDROID_SERIAL'), help='已连接的安卓设备序列号')
parser.add_argument('--tap', nargs=2, type=int)
parser.add_argument('--swipe', nargs=5, type=int)
parser.add_argument('--portrait-input', action='store_true', help='MuMu input frame remains 1080x1920 while screen is rotated')
args = parser.parse_args()
if args.tap and args.swipe:
    parser.error('Choose one action')
root = Path(__file__).resolve().parent.parent
adb = [args.adb]
if args.serial:
    adb += ['-s', args.serial]
if args.tap:
    point = [1080 - args.tap[1], args.tap[0]] if args.portrait_input else args.tap
    subprocess.run(adb + ['shell', 'input', 'tap'] + list(map(str, point)), check=True)
elif args.swipe:
    points = [1080-args.swipe[1], args.swipe[0], 1080-args.swipe[3], args.swipe[2], args.swipe[4]] if args.portrait_input else args.swipe
    subprocess.run(adb + ['shell', 'input', 'swipe'] + list(map(str, points)), check=True)
if args.tap or args.swipe:
    time.sleep(1)
folder = root / 'capture' / 'leaderboard_screens'
folder.mkdir(parents=True, exist_ok=True)
path = folder / (args.name + '.png')
image = subprocess.check_output(adb + ['exec-out', 'screencap', '-p'])
if not image.startswith(b'\x89PNG\r\n\x1a\n'):
    raise RuntimeError('No PNG returned')
path.write_bytes(image)
meta = {'captured_at': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),
        'image': str(path), 'tap': args.tap, 'swipe': args.swipe}
path.with_suffix('.meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
subprocess.run([r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe', '-NoProfile',
                '-File', str(root / 'collector' / 'ocr_rank_image.ps1'),
                '-ImagePath', str(path), '-OutputPath', str(path.with_suffix('.ocr.json'))], check=True)
ocr = json.loads(path.with_suffix('.ocr.json').read_text('utf-8'))
for line in ocr['lines']:
    words = [w for w in line['words'] if 460 <= w['x'] <= 1100 and 180 <= w['y'] < 815]
    if words:
        print(round(min(w['y'] for w in words)), ''.join(w['text'] for w in words))
