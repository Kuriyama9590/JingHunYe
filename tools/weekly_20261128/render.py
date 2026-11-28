"""Render the reviewed November 28 edition as stills and a motion report."""

import argparse
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

from PIL import Image, ImageDraw, ImageOps

from data import build_data
from data_pages import render_data_pages
from front_pages import render_front_pages
from style import H, ROOT, W, font


OUTPUT = ROOT / 'outputs/weekly_images/2026-11-28/20261128_101626_周报十六图'
VIDEO = '惊魂夜巅峰排行榜_第三期_动态周报.mp4'
OVERVIEW = '十六图总览.jpg'
DATA = '周报数据.json'
PACKAGE = '惊魂夜巅峰排行榜_第三期_十六图.zip'


def validate_pages(pages):
    found = [page['file'].split('_', 1)[0] for page in pages]
    if found != [f'{n:02d}' for n in range(1, 17)]:
        raise ValueError('The page order or count differs from the agreed sixteen-page edition')
    for page in pages:
        for layer, mode in (('background', 'RGB'), ('foreground', 'RGBA')):
            image = page[layer]
            if image.size != (W, H) or image.mode != mode:
                raise ValueError(f'Invalid {layer} on {page["file"]}')


def write_overview(output, pages):
    columns, gap, margin = 4, 14, 24
    thumbnail_width = 256
    thumbnail_height = 342
    cell_height = thumbnail_height + 39
    sheet = Image.new('RGB', (
        2 * margin + columns * thumbnail_width + (columns - 1) * gap,
        70 + margin + 4 * cell_height,
    ), '#101923')
    draw = ImageDraw.Draw(sheet)
    draw.text((margin, 24), '惊魂夜 · 巅峰排行榜  /  第 3 期',
              fill='#eaf4f5', font=font(31, True), anchor='lt')
    for index, page in enumerate(pages):
        row, col = divmod(index, columns)
        x = margin + col * (thumbnail_width + gap)
        y = 70 + row * cell_height
        with Image.open(output / page['file']) as image:
            thumb = ImageOps.contain(image, (thumbnail_width, thumbnail_height))
            sheet.paste(thumb, (x, y))
        label = Path(page['file']).stem.replace('_', '  ', 1)
        draw.text((x, y + thumbnail_height + 7), label,
                  fill='#d5e7ed', font=font(16), anchor='lt')
    sheet.save(output / OVERVIEW, quality=94, subsampling=0)


def write_stills(output, pages, data):
    for page in pages:
        target = output / page['file']
        image = Image.alpha_composite(page['background'].convert('RGBA'), page['foreground'])
        image.convert('RGB').save(target, compress_level=4)
        with Image.open(target) as check:
            check.verify()

    write_overview(output, pages)
    records = dict(data)
    records['page_order'] = [{'file': page['file'], 'title': page['title']} for page in pages]
    records['numbering_basis'] = '按工作区已归档的 11 月 14 日和 11 月 20 日两期周报续排'
    records['cover_art'] = '素材/周报封面/2026-11-28_石英/10_石英_周报生成主视觉.png'
    records['motion'] = '背景缓动和榜单边缘扫光由代码合成，图表保持固定'
    (output / DATA).write_text(json.dumps(records, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    with ZipFile(output / PACKAGE, 'w', compression=ZIP_STORED) as package:
        for path in [*(page['file'] for page in pages), OVERVIEW, DATA]:
            package.write(output / path, arcname=path)
    print(f'已核验并导出 {len(pages)} 张周报图', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    parser.add_argument('--data', type=Path, help='用已审定的周报数据 JSON 复现')
    parser.add_argument('--still-only', action='store_true', help='只生成图片和图包')
    parser.add_argument('--video-only', action='store_true', help='只生成动态版')
    parser.add_argument('--cover-motion', type=Path, help='把模型生成的短片用作动态封面底图')
    args = parser.parse_args()
    if args.still_only and args.video_only:
        parser.error('请选择一种单独导出方式')
    args.output.mkdir(parents=True, exist_ok=True)
    data = json.loads(args.data.read_text(encoding='utf-8')) if args.data else build_data()
    pages = [*render_front_pages(data), *render_data_pages(data)]
    validate_pages(pages)
    if not args.video_only:
        write_stills(args.output, pages, data)
    if not args.still_only:
        from motion import render_video

        render_video(pages, args.output / VIDEO, cover_motion=args.cover_motion)
        print('动态周报已导出', flush=True)


if __name__ == '__main__':
    main()
