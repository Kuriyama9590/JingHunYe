"""Cover and the official patch notes for the November 28 weekly report."""

from functools import lru_cache
from pathlib import Path
import re

from PIL import Image, ImageDraw, ImageFont, ImageOps

from decoration import add_frame_trim, add_page_mark, add_portrait_halo
from style import H, ROOT, W, background, font, footer, portrait


PALE = (240, 244, 248)
MUTED = (181, 192, 208)
ICE = (179, 215, 237)
ROSE = (246, 144, 157)
JADE = (124, 224, 180)
COVER_ART = ROOT / "素材/周报封面/2026-11-28_石英/10_石英_周报生成主视觉.png"
DISPLAY_FONT = ROOT / "collector/data/poster_fonts/ZCOOLKuaiLe-Regular.ttf"
SYSTEM_FONTS = Path('C:/Windows/Fonts')


def _tint_color(color, opacity):
    return (*color, opacity)


def _cover(data):
    with Image.open(COVER_ART) as artwork:
        # Preserve the title area near the top of portrait-oriented artwork.
        art = ImageOps.fit(artwork.convert("RGB"), (W, H), Image.Resampling.LANCZOS,
                           centering=(0.50, 0.25))
    shadow = Image.linear_gradient("L").resize((W, H)).point(
        lambda value: round(115 * max(0.0, 1 - value / 106))
    )
    dark = Image.new("RGB", (W, H), (5, 13, 23))
    art = Image.composite(dark, art, shadow)

    foreground = Image.new("RGBA", (W, H))
    draw = ImageDraw.Draw(foreground)
    for label, position, size, color in (
        ("惊魂夜", (76, 177), 94, "#c5d9d3"),
        ("巅峰排行榜", (71, 288), 130, "#fff0cd"),
    ):
        face = ImageFont.truetype(str(DISPLAY_FONT), size)
        x, y = position
        draw.text((x + 5, y + 7), label, font=face, fill="#294747", anchor="lt",
                  stroke_width=3, stroke_fill="#091720")
        draw.text(position, label, font=face, fill=color, anchor="lt",
                  stroke_width=2, stroke_fill="#0b1c25")

    stamp = str(data["date"]).replace("-", ".")
    issue_line = f"{stamp}  ·  第 {data['issue']} 期"
    draw.text((80, 445), issue_line, font=font(32, True), fill="#d2e4da", anchor="lt",
              stroke_width=2, stroke_fill="#0b1c25")

    return {
        "file": "01_封面.png",
        "title": "石英封面",
        "background": art,
        "foreground": foreground,
        "accent": ICE,
    }


@lru_cache(maxsize=18)
def _patch_font(size, weight='regular'):
    filename = {'regular': 'Deng.ttf', 'bold': 'Dengb.ttf', 'number': 'bahnschrift.ttf'}[weight]
    path = SYSTEM_FONTS / filename
    return ImageFont.truetype(str(path), size) if path.is_file() else font(size, weight != 'regular')


def _patch_text(draw, xy, value, size, fill=PALE, weight='regular'):
    draw.text(xy, value, fill=fill, font=_patch_font(size, weight), anchor='lt')


def _patch_heading(draw):
    draw.polygon(((65, 131), (93, 131), (103, 139), (73, 139)), fill=ICE)
    _patch_text(draw, (116, 124), '11.26 更新公告', 26, ICE, 'bold')
    title = '新赛季与版本改动'
    face = _patch_font(65, 'bold')
    x = 65
    for character in title:
        draw.text((x, 170), character, font=face, fill=PALE, anchor='lt')
        x += face.getlength(character) + 3
    _patch_text(draw, (68, 257), '巅峰 2v8 新赛季于 11 月 27 日 18:00 开启', 28, MUTED)


def _patch_metric(draw, x, baseline, metric, accent):
    for fragment in re.split(r'(\d+)', metric):
        if fragment:
            face = _patch_font(70, 'number') if fragment.isdecimal() else _patch_font(45, 'bold')
            draw.text((x, baseline), fragment, fill=accent, font=face, anchor='ls')
            x += face.getlength(fragment)


def _patch_lines(draw, value, width):
    face = _patch_font(25)
    line = ''
    for character in value:
        if line and draw.textlength(line + character, font=face) > width:
            yield line
            line = ''
        line += character
    if line:
        yield line


def _mechanics_card(foreground, top, accent, role_id, role, metric, metric_detail, rows):
    left, right = 64, 908
    bottom = top + 404
    draw = ImageDraw.Draw(foreground)
    draw.rounded_rectangle((left, top, right, bottom), radius=24,
                           fill=(11, 16, 28, 239), outline=_tint_color(accent, 180), width=2)
    box = (left, top, right, bottom)
    add_frame_trim(foreground, box, accent, 'hunter')
    draw.line(((left + 34, top + 85), (right - 192, top + 85)),
              fill=_tint_color(accent, 80), width=1)

    # The portrait sits in its own gutter, leaving the text grid unobstructed.
    add_portrait_halo(foreground, right - 178, top + 11, 163, accent)
    foreground.alpha_composite(portrait("hunter", role_id, 137), (right - 165, top + 24))

    _patch_text(draw, (left + 35, top + 31), role, 38, PALE, 'bold')
    _patch_metric(draw, left + 34, top + 151, metric, accent)
    _patch_text(draw, (left + 38, top + 175), metric_detail, 27, MUTED)
    draw.line(((left + 34, top + 224), (right - 34, top + 224)),
              fill=_tint_color(accent, 81), width=1)

    y = top + 251
    for label, description in rows:
        draw.rounded_rectangle((left + 35, y + 7, left + 40, y + 23), radius=2, fill=accent)
        _patch_text(draw, (left + 55, y), label, 27, PALE, 'bold')
        lines = list(_patch_lines(draw, description, right - left - 252))
        for index, line in enumerate(lines):
            _patch_text(draw, (left + 222, y + index * 27), line, 25, MUTED)
        y += max(45, len(lines) * 27 + 9)
    return {'box': box, 'color': accent}


def _version():
    base = background()
    foreground = Image.new("RGBA", (W, H))
    add_page_mark(foreground, ICE, camp='hunter')
    draw = ImageDraw.Draw(foreground)
    _patch_heading(draw)
    first = _mechanics_card(foreground, 315, ROSE, 8, "血衣教师 · 礼温", "60 秒 → 40 秒",
                    "局内超级成长「远日点」持续时间", [
                        ("猩红日蚀", "累计 3 点伤害 → 2v8 累计 4 次伤害"),
                        ("血月潮引", "透视吸取范围提高至 45 米，角度扩大 50%"),
                    ])
    second = _mechanics_card(foreground, 740, JADE, 6, "冥蛇 · 佩姬", "开局可用 2 次",
                    "「审判之眼」2v8 初始次数", [
                        ("忏悔", "受伤保留，叠满 3 层触发伤害或到期时清除"),
                        ("阴燃之火", "加宽 30%，点燃交互物 15 秒，逃生者互动叠 1 层忏悔"),
                        ("三重判罚", "向两侧增加短程伴生火"),
                    ])
    footer(draw, 2, ICE, "来源  蛋仔派对 11 月 26 日更新公告")
    return {
        "file": "02_新赛季与版本改动.png",
        "title": "新赛季与版本改动",
        "background": base,
        "foreground": foreground,
        "accent": ICE,
        "effects": [first, second],
    }


def render_front_pages(data):
    return [_cover(data), _version()]
