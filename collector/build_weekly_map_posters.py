"""Render the weekly map chapter as five numbered 3:4 Douyin images."""
import argparse
import filecmp
import hashlib
import json
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from itertools import count
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from build_daily_posters import ROOT, SIZE, load_art
from poster_visuals import Canvas
from weekly_map_statistics import summarize_week


BACKGROUNDS = ROOT / '素材/周报地图背景'
FONT = ROOT / 'collector/data/poster_fonts/NotoSansSC-VF.ttf'
GOLD, GRAY, TEAL = '#ffb778', '#adbab6', '#80e4c4'
RESULTS = [('hunter_win', '追捕胜', GOLD), ('draw', '平局', GRAY), ('escape_win', '逃生胜', TEAL)]
HUNTER_RANK_LIMIT = 5


@dataclass(frozen=True)
class MapTheme:
    frame: str
    accent: str
    edge: str
    row_fill: str
    backdrop_opacity: int


MAP_THEME = {
    '惊魂马戏团': MapTheme('brass', '#f0c5da', '#b69395', '#352c36', 96),
    '惊魂火车站': MapTheme('pipe', '#bcdded', '#91a3b5', '#23333e', 108),
    '惊魂码头': MapTheme('wood', '#ade5de', '#a49374', '#293637', 173),
    '惊魂不夜楼': MapTheme('ghost', '#f2bcce', '#8ab9ac', '#302e38', 134),
}


def map_frame(canvas, box, theme, compact=False):
    """Carry each scene's trim onto the report frames, along the outer rails only."""
    canvas.panel(box, fill=(12, 22, 29, 246), outline=theme.edge, style=theme.frame,
                 brass_corners=(42, 8) if compact else (70, 18))
    corner = Image.new('RGBA', (154, 56))
    d = ImageDraw.Draw(corner)
    if theme.frame == 'brass':
        # The canvas tent's three-colour bunting follows the brass filigree.
        d.line((49, 6, 62, 10, 93, 14, 116, 12, 144, 6), fill='#c9aa85', width=2)
        for x, y, color in ((61, 10, '#c58b9e'), (81, 13, '#b7a275'), (101, 13, '#78a69f')):
            d.polygon([(x, y), (x + 13, y + 1), (x + 6, y + 11)], fill=color)
            d.line((x + 1, y + 1, x + 6, y + 9), fill='#e4c9b0', width=1)
    elif theme.frame == 'pipe':
        # A steel corner joint meets the rose diamond lattice of the station windows.
        d.polygon([(2, 48), (2, 16), (16, 2), (57, 2), (49, 9), (20, 9),
                   (9, 20), (9, 41)], fill='#405364', outline='#adc1be', width=2)
        d.line((15, 22, 25, 12, 132, 12), fill='#73838f', width=2)
        for x in range(48, 115, 19):
            d.polygon([(x, 12), (x + 9, 5), (x + 18, 12), (x + 9, 19)],
                      fill='#4d394b', outline='#c198ae', width=2)
        for x, y in ((6, 29), (31, 6)):
            d.ellipse((x - 2, y - 2, x + 2, y + 2), fill='#d5c9ac')
    elif theme.frame == 'wood':
        # A timber joint with a short run of knotted dock net along the edge.
        d.line((5, 46, 5, 18, 18, 5, 132, 5), fill='#68563f', width=6)
        d.line((3, 44, 3, 17, 17, 3, 131, 3), fill='#c4aa7d', width=2)
        d.line((10, 35, 10, 19, 21, 10, 39, 10), fill='#9ea99a', width=2)
        for x in range(40, 120, 16):
            d.line((x, 5, x + 8, 17, x + 16, 5), fill='#a4b5a5', width=2)
            d.line((x, 17, x + 8, 5, x + 16, 17), fill='#7c8d80', width=1)
            d.ellipse((x + 6, 15, x + 9, 18), fill='#d5c49d')
        d.line((40, 18, 120, 18), fill='#9a8c70', width=1)
    else:
        # The inset mint and rose tubes take their stepped outline from the façade sign.
        tube = [(3, 49), (3, 23), (10, 23), (10, 14), (20, 14), (20, 6),
                (48, 6), (54, 2), (108, 2)]
        d.line(tube, fill='#486f70', width=7, joint='curve')
        d.line(tube, fill='#a7dcc9', width=3, joint='curve')
        d.line((12, 40, 12, 30, 20, 30, 20, 20, 30, 20, 30, 13, 71, 13, 78, 8, 129, 8),
               fill='#c394aa', width=2)
        d.ellipse((128, 6, 132, 10), fill='#e1c6ab')
    if compact:
        corner = corner.resize((104, 38), Image.Resampling.LANCZOS)
    x0, y0, x1, y1 = box
    for right, bottom in ((False, False), (True, False), (False, True), (True, True)):
        piece = corner.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if right else corner
        if bottom:
            piece = piece.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        left = x1 + 4 - piece.width if right else x0 - 3
        top = y1 + 4 - piece.height if bottom else y0 - 3
        canvas.image.paste(piece, (left, top), piece)


def date_span(first, last):
    start, end = (datetime.fromisoformat(value).strftime('%m.%d') for value in (first, last))
    return start if start == end else f'{start}–{end}'


def issue_heading(canvas, summary, title, games, accent):
    canvas.text(75, 145, '逃出惊魂夜 · 地图周报', 28, accent, face='display')
    canvas.text(889, 145, summary['as_of'].replace('-', '.'), 25, canvas.muted, True, 'rt')
    canvas.headline(73, 194, title, 70)
    collected = date_span(summary['collection_first_date'], summary['collection_last_date'])
    played = date_span(summary['actual_first_start'], summary['actual_last_start'])
    canvas.text(76, 281, f'采集 {collected}   ·   开局 {played}   ·   胜率样本 {games:,} 场',
                26, canvas.muted, max_width=812)


def result_panel(canvas, stats, theme=None):
    top = 336
    box = (74, top, 892, top + 230)
    if theme:
        map_frame(canvas, box, theme)
    else:
        canvas.panel(box, fill=(14, 25, 29, 246), outline='#a48d67', style='brass',
                     brass_corners=(76, 20))
    edge = theme.edge if theme else '#a48d67'
    for x in (350, 616):
        canvas.draw.line((x, top + 40, x, top + 167), fill='#4b5657', width=1)
        for y in (top + 35, top + 172):
            canvas.draw.polygon([(x, y - 3), (x + 3, y), (x, y + 3), (x - 3, y)], fill=edge)
    for index, (key, label, color) in enumerate(RESULTS):
        item, x = stats[key], (218, 483, 748)[index]
        canvas.text(x, top + 25, label, 32, color, True, 'mt')
        value = f"{item['percent']}%" if item['percent'] is not None else '—'
        canvas.text(x, top + 71, value, 70 if key != 'draw' else 53, color, True, 'mt', max_width=244)
        canvas.text(x, top + 151, f"{item['count']:,} 场", 29, canvas.ink, anchor='mt')
    left, width = 116, 734
    y = top + 195
    if stats['games']:
        canvas.draw.rectangle((left - 3, y - 3, left + width + 2, y + 16),
                              fill='#101d22', outline=edge, width=1)
        previous, running = 0, 0
        for key, _, color in RESULTS:
            running += stats[key]['count']
            end = round(width * running / stats['games'])
            if end > previous:
                canvas.draw.rectangle((left + previous, y, left + end - 1, y + 13), fill=color)
            previous = end


def draw_overview(summary, page=1, page_count=5):
    canvas = Canvas(FONT, FONT)
    stats = summary['overall']
    issue_heading(canvas, summary, '总体追逃胜率', stats['games'], '#e6c781')
    result_panel(canvas, stats)
    advantage = stats['escape_win']['count'] - stats['hunter_win']['count']
    highlight = ('追逃双方胜场相同' if advantage == 0 else
                 f'{"逃生" if advantage > 0 else "追捕"}比{"追捕" if advantage > 0 else "逃生"}多赢 {abs(advantage):,} 场')
    lead_color = TEAL if advantage > 0 else GOLD if advantage < 0 else canvas.ink
    canvas.text(77, 619, highlight, 51, lead_color, True, face='display')
    canvas.text(78, 690, f"双方胜率相差 {100 * abs(advantage) / stats['games']:.2f} 个百分点",
                30, canvas.ink)
    canvas.draw.line((76, 758, 889, 758), fill='#726e5c', width=2)
    canvas.text(76, 793, '各地图有效对局', 40, canvas.ink, True, face='display')
    for i, entry in enumerate(summary['maps']):
        x, y = 74 + (i % 2) * 417, 862 + (i // 2) * 116
        theme = MAP_THEME[entry['name']]
        map_frame(canvas, (x, y, x + 400, y + 100), theme, compact=True)
        canvas.text(x + 24, y + 50, entry['name'], 31, canvas.ink, True, 'lm')
        canvas.text(x + 373, y + 50, f"{entry['games']:,} 场", 32, theme.accent, True, 'rm')
    canvas.text(77, 1098, f"胜率取自本周 {len(summary['sources'])} 批两榜公开战绩，完整真人巅峰 2v8 按场去重。",
                22, canvas.muted, max_width=812)
    board = summary['board_hunter_sample']
    canvas.text(77, 1128, f"追捕榜累计 {board['board_players']:,} 人上榜，其中 {board['players_with_picks']:,} 人"
                f"留下 {board['picks']:,} 次有效选角记录。", 23, canvas.ink, max_width=812)
    partial = [s for s in summary['sources'] if s['unavailable_details']]
    if partial:
        label = (f"{date.fromisoformat(partial[0]['collection_date']):%m.%d} 批次"
                 if len(partial) == 1 else f"{len(partial)} 个批次合计")
        missing = sum(s['unavailable_details'] for s in partial)
        canvas.text(77, 1159, f'{label}缺 {missing} 条对局详情，仅计已核实的有效对局。',
                    21, canvas.muted, max_width=812)
    canvas.footer({'page_count': page_count, 'report_type': 'weekly_cumulative'}, page, TEAL, page_is_absolute=True)
    return canvas.image


def top_hunters(map_stats):
    return [role for role in map_stats['hunter_roles'] if role['rank'] <= HUNTER_RANK_LIMIT]


def ranked_hunters(canvas, map_stats, art, theme):
    canvas.text(76, 637, '榜前追捕选角前五', 46, canvas.ink, True, face='display')
    canvas.text(887, 651, f"{map_stats['players_with_hunter_picks']:,} 人 · {map_stats['hunter_picks']:,} 次选角",
                26, canvas.muted, anchor='rt')
    map_frame(canvas, (74, 701, 892, 1128), theme)
    leaders = top_hunters(map_stats)
    if not leaders:
        canvas.text(483, 914, '本图暂无榜前选角记录', 34, canvas.muted, anchor='mt')
        return

    # Ties can take a map past five entries. All twelve known hunters fit in two columns.
    split = len(leaders) > 7
    row_count = max(HUNTER_RANK_LIMIT, (len(leaders) + 1) // 2 if split else len(leaders))
    row_height = 360 // row_count
    groups = (leaders[:row_count], leaders[row_count:]) if split else (leaders,)
    for column, group in enumerate(groups):
        left = 88 + column * 400
        right = left + (389 if split else 790)
        rank_x = left + (24 if split else 38)
        portrait_x = left + (48 if split else 68)
        name_x = left + (93 if split else 142)
        count_x = right - (110 if split else 229)
        rate_x = right - (9 if split else 21)
        header_size = 21 if split else 25
        for x, label, anchor in ((rank_x, '名次', 'mt'), (name_x, '角色' if split else '追捕角色', 'lt'),
                                 (count_x, '次数' if split else '选用次数', 'rt'),
                                 (rate_x, '占比' if split else '选用占比', 'rt')):
            canvas.text(x, 722, label, header_size, canvas.muted, anchor=anchor)
        canvas.draw.line((left + 11, 751, right - 11, 751), fill=theme.edge, width=2)

        for index, role in enumerate(group):
            top = 754 + index * row_height
            cy = top + row_height // 2
            bottom = top + row_height - 2
            row_box = (left, top, right, bottom)
            canvas.draw.rectangle(row_box, fill='#19272e' if index % 2 else theme.row_fill)
            canvas.role_frame(row_box, 'hunter', [role['hero_id']], compact=True)
            for rule_x in (count_x - (75 if split else 127), count_x + (13 if split else 29)):
                canvas.draw.line((rule_x, top + 10, rule_x, bottom - 10), fill='#3a494b', width=1)
            canvas.text(rank_x, cy, f"{role['rank']:02}", 23 if split else 32, theme.accent, True, 'mm')
            icon = min(40 if split else 65, row_height - 8)
            canvas.art(art[f"hunter:{role['hero_id']}"]['icon'],
                       (portrait_x, cy - icon // 2, icon, icon), trim=True)
            name, _, title = role['name'].partition('（')
            name_box = canvas.text(name_x, cy, name, 27 if split else 38, canvas.ink, True,
                                   'lm', max_width=105 if split else 162)
            if title and not split:
                job_x = name_box[2] + 14
                canvas.text(job_x, cy + 2, title.rstrip('）'), 25, canvas.muted, anchor='lm',
                            max_width=count_x - 140 - job_x)
            canvas.text(count_x, cy, f"{role['picks']:,}", 27 if split else 39, canvas.ink, True, 'rm',
                        max_width=68 if split else 113)
            canvas.text(rate_x, cy, f"{role['percent']}%", 28 if split else 46, GOLD, True, 'rm',
                        max_width=82 if split else 160)


def draw_map(summary, map_stats, page, art, page_count=5):
    name = map_stats['name']
    canvas = Canvas(FONT, FONT, background=BACKGROUNDS / f'{name}.png')
    theme = MAP_THEME[name]
    # The soft backing protects small numbers against fog and bright edge details.
    mask = Image.new('L', SIZE)
    ImageDraw.Draw(mask).rounded_rectangle((-146, 75, 925, 1260), radius=64, fill=theme.backdrop_opacity)
    canvas.image.paste((6, 15, 23), (0, 0, *SIZE), mask.filter(ImageFilter.GaussianBlur(43)))
    issue_heading(canvas, summary, name, map_stats['games'], theme.accent)
    result_panel(canvas, map_stats, theme)
    if map_stats['games']:
        overall = summary['overall']
        diff = (map_stats['hunter_win']['count'] / map_stats['games'] -
                overall['hunter_win']['count'] / overall['games']) * 100
        comparison = ('追捕胜率与总体持平' if round(diff, 2) == 0 else
                      f"追捕胜率比总体{'高' if diff > 0 else '低'} {abs(diff):.2f} 个百分点")
        canvas.text(77, 587, comparison, 30, theme.accent, True, max_width=800)
    ranked_hunters(canvas, map_stats, art, theme)
    depths = {s['hunter_board_size'] for s in summary['sources']}
    roster = f'追捕榜前 {next(iter(depths))} 名' if len(depths) == 1 else '追捕榜玩家'
    canvas.text(77, 1149, f'只计当批{roster}本人的公开战绩，占比按本图榜前选角总次数计算。',
                23, canvas.muted, max_width=812)
    canvas.footer({'page_count': page_count, 'report_type': 'weekly_cumulative'}, page, theme.accent, page_is_absolute=True)
    return canvas.image


def build(as_of, parent):
    summary = summarize_week(as_of)
    roles = {r['hero_id']: r for m in summary['maps'] for r in top_hunters(m)}
    summary['displayed_hunter_rank_limit'] = HUNTER_RANK_LIMIT
    art = load_art({'sides': {'hunter': {'roles': list(roles.values())}}})
    names = ['01_总体追逃胜率.png'] + [
        f"{i:02}_{m['name']}.png" for i, m in enumerate(summary['maps'], 2)]
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent, prefix='.map-') as temporary:
        stage = Path(temporary) / '五图'
        stage.mkdir()
        pages = [draw_overview(summary)] + [
            draw_map(summary, m, i, art) for i, m in enumerate(summary['maps'], 2)]
        for name, page in zip(names, pages, strict=True):
            if page.size != SIZE:
                raise ValueError('图文尺寸有误')
            page.save(stage / name, format='PNG')
        # An even contact sheet keeps each map at the same readable preview scale.
        sheet = Image.new('RGB', (1352, 1192), '#122023')
        positions = [(228, 8), (684, 8), (8, 602), (460, 602), (912, 602)]
        for page, position in zip(pages, positions, strict=True):
            sheet.paste(page.resize((432, 576), Image.Resampling.LANCZOS), position)
        sheet.save(stage / '五图预览.jpg', quality=91, subsampling=0)
        summary['images'] = {n: hashlib.sha256((stage / n).read_bytes()).hexdigest() for n in names}
        meta = '数据与口径.json'
        (stage / meta).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        with zipfile.ZipFile(stage / '抖音地图胜率五图.zip', 'w', zipfile.ZIP_STORED) as package:
            for name in names:
                info = zipfile.ZipInfo(name, (as_of.year, as_of.month, as_of.day, 0, 0, 0))
                package.writestr(info, (stage / name).read_bytes())
        for edition in count(1):
            suffix = '' if edition == 1 else f'_{edition}'
            dest = parent / f'地图胜率五图{suffix}'
            if dest.exists():
                if all((dest / p.name).is_file() and filecmp.cmp(dest / p.name, p, shallow=False)
                       for p in stage.iterdir()):
                    return dest
                continue
            try:
                stage.rename(dest)
                return dest
            except FileExistsError:
                continue


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='汇总本周各采集批次全部有效对局的五张地图专题图')
    parser.add_argument('--date', required=True, type=date.fromisoformat, help='北京时间出刊日期')
    parser.add_argument('--output-parent', type=Path, help='存放五图文件夹的父目录')
    args = parser.parse_args()
    print(build(args.date, args.output_parent or ROOT / 'outputs/weekly_images' / args.date.isoformat()))
