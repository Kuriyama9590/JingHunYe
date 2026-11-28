"""Shared typography, art and palette for the November 28 weekly report."""

from functools import lru_cache
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


ROOT = Path(__file__).resolve().parents[2]
W, H = 1080, 1440
PAPER = '#edf3f5'
MUTED = '#b0c0cc'
INK = '#090f17'
MAP_ART = ROOT / '素材/周报地图背景'
MAP_ILLUSTRATIONS = ROOT / '素材/周报地图插画'
PORTRAITS = ROOT / 'collector/data/poster_assets'
SHIYING = ROOT / '素材/周报封面/2026-11-28_石英'
MAP_COLORS = {
    '惊魂马戏团': (236, 184, 123),
    '惊魂火车站': (132, 216, 207),
    '惊魂码头': (127, 189, 230),
    '惊魂不夜楼': (238, 158, 134),
}


def palette(map_name=None):
    return MAP_COLORS.get(map_name, (175, 210, 229))


@lru_cache(maxsize=96)
def font(size, bold=False):
    path = ROOT / 'collector/data/poster_fonts/NotoSansSC-VF.ttf'
    if path.is_file():
        face = ImageFont.truetype(str(path), size)
        face.set_variation_by_axes([700 if bold else 450])
        return face
    name = 'msyhbd.ttc' if bold else 'msyh.ttc'
    return ImageFont.truetype(f'C:/Windows/Fonts/{name}', size)


def text(draw, xy, text, size, fill=PAPER, bold=False, anchor=None):
    draw.text(xy, str(text), fill=fill, font=font(size, bold), anchor=anchor or 'lt')


@lru_cache(maxsize=16)
def display_font(size):
    return ImageFont.truetype(str(ROOT / 'collector/data/poster_fonts/ZCOOLKuaiLe-Regular.ttf'), size)


def _fit(draw, value, size, max_width, bold=False, minimum=21):
    while size > minimum and draw.textlength(value, font=font(size, bold)) > max_width:
        size -= 1
    return size


def header(draw, kicker, title, subtitle, accent):
    draw.rounded_rectangle((65, 130, 99, 137), radius=3, fill=accent)
    text(draw, (114, 124), kicker, _fit(draw, kicker, 25, 782, True), accent, True)
    face = display_font(68)
    if draw.textlength(title, font=face) > 734:
        face = display_font(62)
    shade = tuple(round(value * 0.32) for value in accent)
    draw.text((70, 179), title, font=face, anchor='lt', fill=shade, stroke_width=3, stroke_fill='#08131b')
    draw.text((65, 173), title, font=face, anchor='lt', fill='#f5e8d2', stroke_width=2, stroke_fill='#101d26')
    if subtitle:
        text(draw, (68, 257), subtitle, _fit(draw, subtitle, 27, 830), MUTED)


def footer(draw, page, accent, note=''):
    draw.line((65, 1198, 910, 1198), fill=(155, 192, 213, 100), width=1)
    text(draw, (65, 1217), f'{int(page):02d}', 22, accent, True)
    if note:
        text(draw, (111, 1220), note, _fit(draw, note, 20, 790, minimum=16), MUTED)


@lru_cache(maxsize=8)
def _background(map_name):
    source = MAP_ART / f'{map_name}.png' if map_name in MAP_COLORS else MAP_ILLUSTRATIONS / '追逃总览.png'
    with Image.open(source) as art:
        background = ImageOps.fit(art.convert('RGB'), (W, H), method=Image.Resampling.LANCZOS)

    # Keep the area behind text evenly dark while retaining the original light at the edges.
    shadow = Image.new('RGBA', (W, H))
    shadow_draw = ImageDraw.Draw(shadow)
    for y in range(H):
        darkness = int(97 + 75 * max(0, 1 - abs(y - 720) / 850))
        shadow_draw.line((0, y, W, y), fill=(6, 12, 21, darkness))
    background = Image.alpha_composite(background.convert('RGBA'), shadow)

    wash = Image.new('RGBA', (W, H))
    wash_draw = ImageDraw.Draw(wash)
    for x in range(W):
        amount = int(78 * max(0, 1 - x / 930))
        wash_draw.line((x, 0, x, H), fill=(5, 9, 17, amount))
    return Image.alpha_composite(background, wash).convert('RGB')


def background(map_name=None):
    return _background(map_name).copy()


@lru_cache(maxsize=1)
def _portraits():
    return json.loads((PORTRAITS / 'avatars.json').read_text(encoding='utf-8'))['roles']


@lru_cache(maxsize=256)
def _portrait(camp, role_id, size):
    if camp == 'hunter' and role_id == 13:
        path = SHIYING / '08_石英_游戏原始头像.png'
    else:
        record = _portraits().get(f'{camp}:{role_id}')
        path = PORTRAITS / record['icon'] if record else None
    portrait = Image.new('RGBA', (size, size))
    if path is None or not path.is_file():
        return portrait
    with Image.open(path) as art:
        art = art.convert('RGBA')
        box = art.getbbox()
        if box:
            art = art.crop(box)
        art = ImageOps.contain(art, (size, size), method=Image.Resampling.LANCZOS)
    portrait.alpha_composite(art, ((size - art.width) // 2, size - art.height))
    return portrait


def portrait(camp, role_id, size):
    return _portrait(camp, int(role_id), size).copy()
