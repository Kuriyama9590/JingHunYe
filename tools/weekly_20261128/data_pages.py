"""Compose the data plates and their independent motion layers for the 11.28 weekly report."""

from datetime import datetime
from math import cos, pi, sin

from PIL import Image, ImageColor, ImageDraw, ImageFilter

from decoration import add_emblem, add_frame_trim, add_page_mark, add_portrait_halo, add_role_ornament
from style import H, W, background, font, footer, header, palette, portrait, text


LEFT = 64
RIGHT = 910
INK = '#f1f5fa'
MUTED = '#b9c6d5'
PANEL = (12, 18, 29, 225)
EDGE = (92, 111, 136, 124)
HUNTER = (239, 185, 135)
SURVIVOR = (137, 217, 203)
OUTCOMES = (
    ('hunter_win', '追捕胜'),
    ('draw', '平局'),
    ('escape_win', '逃生胜'),
)
QUIET_OUTCOME_COLORS = {
    'hunter_win': (134, 117, 106),
    'draw': (171, 178, 188),
    'escape_win': (87, 129, 132),
}
CAMP_NAMES = {'hunter': '追捕', 'survivor': '逃生'}


def rgb(color):
    return ImageColor.getrgb(color) if isinstance(color, str) else tuple(color)


def alpha(color, opacity):
    return (*rgb(color), opacity)


def panel(draw, box, fill=PANEL, outline=EDGE, radius=19):
    draw.rounded_rectangle(box, radius, fill=fill, outline=outline, width=1)


def fit(draw, xy, value, size, max_width, fill=INK, bold=False, anchor='lm'):
    value = str(value)
    while size > 15 and draw.textlength(value, font=font(size, bold)) > max_width:
        size -= 1
    text(draw, xy, value, size, fill, bold, anchor)


def focus_frame(foreground, draw, box, accent, radius=12):
    """Keep the bright border and bloom at the edge of the active card."""
    left, top, right, bottom = box
    margin = 18
    width, height = right - left, bottom - top
    glow = Image.new('RGBA', (width + 2 * margin + 1, height + 2 * margin + 1))
    ImageDraw.Draw(glow).rounded_rectangle(
        (margin, margin, margin + width, margin + height), radius,
        outline=alpha(accent, 166), width=5,
    )
    foreground.alpha_composite(glow.filter(ImageFilter.GaussianBlur(7)), (left - margin, top - margin))
    draw.rounded_rectangle(box, radius, outline=alpha(accent, 211), width=2)
    draw.line((left + radius, top + 2, right - radius, top + 2), fill=alpha(accent, 75), width=1)
    draw.line((left + radius + 6, top, left + radius + 54, top), fill=alpha(accent, 255), width=3)
    draw.line((right - radius - 39, bottom, right - radius - 6, bottom),
              fill=alpha(accent, 230), width=2)
    x, y = left + radius + 9, top
    draw.polygon(((x, y - 4), (x + 7, y), (x, y + 4), (x - 7, y)), fill=(241, 251, 255, 241))


def victory_frame(foreground, draw, box, color):
    left, top, right, bottom = box
    width, height, pad = right - left, bottom - top, 22
    frame = Image.new('RGBA', (width + 2 * pad + 1, height + 2 * pad + 1))
    stroke = ImageDraw.Draw(frame)
    for y in range(height):
        strength = int(88 * (1 - y / height) ** 2) + 16
        inset = max(0, 16 - min(y, height - y))
        stroke.line((pad + inset, pad + y, pad + width - inset, pad + y), fill=(*color, strength))
    glow = Image.new('RGBA', frame.size)
    glow_draw = ImageDraw.Draw(glow)
    ramp = ((pad - 4, pad + 22), (pad + 22, pad - 4), (pad + width - 22, pad - 4),
            (pad + width + 4, pad + 22), (pad + width + 4, pad + height - 23),
            (pad + width - 23, pad + height + 4), (pad + 23, pad + height + 4),
            (pad - 4, pad + height - 23), (pad - 4, pad + 22))
    glow_draw.line(ramp, fill=(*color, 215), width=8, joint='curve')
    frame.alpha_composite(glow.filter(ImageFilter.GaussianBlur(10)))
    foreground.alpha_composite(frame, (left - pad, top - pad))

    outline = [(x + left - pad, y + top - pad) for x, y in ramp]
    draw.line(outline, fill=(*color, 239), width=3, joint='curve')
    draw.line((left + 23, top + 3, right - 20, top + 3), fill=(*color, 113), width=1)
    draw.line((left + 38, top - 4, left + 106, top - 4), fill=(244, 255, 254, 245), width=3)
    draw.line((right - 110, bottom + 4, right - 26, bottom + 4), fill=(*color, 247), width=2)
    for x, y, radius in ((left + 25, top - 5, 7), (left + 112, top - 10, 3),
                         (right - 14, bottom + 5, 5), (right + 7, bottom - 18, 3)):
        draw.polygon(((x, y - radius), (x + radius + 2, y), (x, y + radius),
                      (x - radius - 2, y)), fill=(224, 255, 247, 240))


def plate(page, file, title, kicker, subtitle, note='', map_name=None, accent=None, camp=None):
    color = rgb(accent or palette(map_name))
    foreground = Image.new('RGBA', (W, H))
    add_page_mark(foreground, color, map_name, camp)
    draw = ImageDraw.Draw(foreground)
    header(draw, kicker, title, subtitle, color)
    footer(draw, page, color, note=note)
    entry = {
        'file': f'{page:02d}_{file}.png',
        'title': title,
        'background': background(map_name),
        'foreground': foreground,
        'accent': color,
        'frame_theme': map_name or camp or 'hunter',
        'effects': [],
    }
    return entry, draw


def percent(value):
    return f'{float(value):.2f}%' if value is not None else '—'


def winner(stats):
    hunters, survivors = (stats[key]['count'] for key in ('hunter_win', 'escape_win'))
    if hunters == survivors:
        return None
    return 'hunter_win' if hunters > survivors else 'escape_win'


def outcome_cards(page, draw, stats, show_bar):
    active = winner(stats)
    top, bottom = 320, 570
    accents = {}
    width = 270
    for index, (key, label) in enumerate(OUTCOMES):
        x0 = LEFT + 288 * index
        x1 = x0 + width
        box = (x0, top, x1, bottom)
        leading = key == active
        tone = page['accent'] if leading else QUIET_OUTCOME_COLORS[key]
        accents[key] = tone
        panel(draw, box, (13, 20, 32, 235) if leading else PANEL)
        if leading:
            victory_frame(page['foreground'], draw, box, tone)
            add_emblem(page['foreground'], 'hunter' if key == 'hunter_win' else 'survivor',
                       x1 - 66, top + 9, 54)
            page['effects'].append({'box': box, 'color': tone, 'kind': 'victory'})
        add_frame_trim(page['foreground'], box, tone, page['frame_theme'], strong=leading)
        cx = (x0 + x1) // 2
        draw.line((x0 + 42, top + 36, x0 + 228, top + 36), fill=alpha(tone, 130), width=1)
        text(draw, (cx, top + 75), label, 31, tone if leading else INK, True, 'mm')
        fit(draw, (cx, top + 145), percent(stats[key]['percent']), 62, width - 20,
            tone if leading else INK, True, 'mm')
        text(draw, (cx, top + 210), f"{stats[key]['count']:,} 场", 27, MUTED, False, 'mm')

    if not show_bar:
        return active
    bar = (LEFT, 616, RIGHT, 656)
    panel(draw, bar, (17, 24, 34, 242), outline=(116, 108, 99, 212), radius=10)
    x0, y0, x1, y1 = bar
    draw.rounded_rectangle((x0 + 5, y0 + 5, x1 - 5, y1 - 5), radius=6,
                           fill=(7, 13, 21, 248), outline=(73, 79, 86, 222))
    draw.line((x0 + 13, y0 + 3, x1 - 13, y0 + 3), fill=(181, 169, 147, 182), width=1)
    start = x0 + 13
    span = x1 - x0 - 26
    previous = start
    count = 0
    games = stats['games']
    if games:
        for key, _ in OUTCOMES:
            count += stats[key]['count']
            end = start + round(span * count / games)
            if end > previous:
                separation = int(previous != start and end - previous > 2)
                left = previous + separation
                fill = accents[key]
                opacity = 228 if key == active else 178
                draw.rectangle((left, y0 + 11, end - 1, y1 - 11), fill=alpha(fill, opacity))
                shine = tuple(round(0.80 * value + 0.20 * 245) for value in fill)
                draw.line((left, y0 + 11, end - 1, y0 + 11), fill=alpha(shine, opacity), width=1)
            previous = end
    return active


def all_map_table(draw, page, maps):
    accent = page['accent']
    text(draw, (LEFT, 722), '四张地图', 36, INK, True, 'lm')
    cols = (414, 573, 718, 874)
    for x, label in zip(cols, ('局数', '追捕胜', '平局', '逃生胜')):
        text(draw, (x, 775), label, 25, MUTED, False, 'rm')
    for index, map_data in enumerate(maps):
        y = 804 + index * 84
        stats = map_data['outcomes']
        active = winner(stats)
        tone = palette(map_data['name'])
        panel(draw, (LEFT, y, RIGHT, y + 71), radius=12)
        draw.line((LEFT + 3, y + 15, LEFT + 3, y + 56), fill=alpha(tone, 196), width=4)
        text(draw, (LEFT + 29, y + 35), map_data['name'], 30, INK, True, 'lm')
        text(draw, (cols[0], y + 35), f"{stats['games']:,}", 29, INK, True, 'rm')
        for x, (key, _) in zip(cols[1:], OUTCOMES):
            leading = key == active
            if leading:
                box = (x - 116, y + 8, x + 14, y + 63)
                panel(draw, box, fill=alpha(tone, 31), outline=alpha(tone, 166), radius=9)
                draw.line((box[0] + 12, box[1], box[0] + 41, box[1]), fill=alpha(tone, 220), width=2)
                page['effects'].append({'box': box, 'color': tone})
            text(draw, (x, y + 35), percent(stats[key]['percent']), 29,
                 tone if leading else INK, True, 'rm')
    add_frame_trim(page['foreground'], (LEFT, 798, RIGHT, 1133), accent, page['frame_theme'])
    draw.line((LEFT, 1157, RIGHT, 1157), fill=alpha(accent, 123), width=1)


def map_result_panel(draw, page, stats, active):
    games = stats['games']
    color = page['accent']
    panel(draw, (LEFT, 625, RIGHT, 1170), (13, 20, 32, 226), outline=alpha(color, 92), radius=22)
    add_frame_trim(page['foreground'], (LEFT, 625, RIGHT, 1170), color, page['frame_theme'])
    text(draw, (94, 669), '胜平负构成', 32, INK, True, 'lm')
    draw.line((95, 707, 883, 707), fill=alpha(color, 113), width=1)
    draw.line((435, 754, 435, 1124), fill=alpha(color, 55), width=1)

    # The arcs are drawn from the exact number of results, before display rounding.
    center_x, center_y, radius = 254, 905, 142
    ring = (center_x - radius, center_y - radius, center_x + radius, center_y + radius)
    draw.ellipse(ring, outline=(42, 56, 75, 226), width=24)
    draw.ellipse((center_x - 103, center_y - 103, center_x + 103, center_y + 103),
                 outline=alpha(color, 58), width=1)
    for index in range(20):
        angle = index * pi / 10 - pi / 2
        tick_end = radius + (17 if index % 2 == 0 else 11)
        draw.line((center_x + (radius + 6) * cos(angle), center_y + (radius + 6) * sin(angle),
                   center_x + tick_end * cos(angle), center_y + tick_end * sin(angle)),
                  fill=alpha(color, 99 if index % 2 else 161), width=1)
    current = -90.0
    for key, _ in OUTCOMES:
        span = 360 * stats[key]['count'] / games if games else 0
        if span > 0:
            space = min(1.0, span / 4)
            tone = color if key == active else QUIET_OUTCOME_COLORS[key]
            draw.arc(ring, current + space, current + span - space, fill=tone, width=24)
            if key == active:
                sheen = tuple(round(0.51 * value + 0.49 * 244) for value in tone)
                draw.arc(ring, current + space, current + span - space, fill=sheen, width=2)
        current += span
    text(draw, (center_x, center_y - 13), f'{games:,}', 65, INK, True, 'mm')
    text(draw, (center_x, center_y + 43), '场有效对局', 26, MUTED, False, 'mm')

    if active and games:
        other = 'escape_win' if active == 'hunter_win' else 'hunter_win'
        margin = stats[active]['count'] - stats[other]['count']
        side = '追捕' if active == 'hunter_win' else '逃生'
        text(draw, (475, 795), f'{side}胜率领先', 32, INK, True, 'lm')
        text(draw, (473, 879), f'{100 * margin / games:.2f}', 83, color, True, 'lm')
        text(draw, (725, 899), '个百分点', 29, MUTED, False, 'lm')
        text(draw, (477, 971), f'净胜 {margin:,} 场', 32, INK, True, 'lm')
    elif games:
        text(draw, (475, 881), '追逃胜场相同', 41, INK, True, 'lm')
    draw.line((475, 1020, 881, 1020), fill=alpha(color, 79), width=1)
    for index, (key, label) in enumerate(OUTCOMES):
        x = 476 + index * 134
        tone = color if key == active else QUIET_OUTCOME_COLORS[key]
        draw.rounded_rectangle((x, 1072, x + 20, 1089), radius=4, fill=tone)
        text(draw, (x + 30, 1081), label, 23, INK, key == active, 'lm')


def win_page(page_number, stats, maps=None, map_name=None):
    title = map_name or '追逃总胜率'
    note = ('胜平负以本图有效局数为分母，胜率差按原始局数计算。' if map_name
            else '胜、平、负均以该范围有效对局数为分母。')
    entry, draw = plate(page_number, title if not map_name else f'{map_name}_胜率', title,
                        '巅峰周报 · 地图胜率' if map_name else '巅峰周报 · 追逃胜率',
                        f"新赛季首夜 · {stats['games']:,} 场有效对局",
                        note=note, map_name=map_name)
    active = outcome_cards(entry, draw, stats, show_bar=maps is not None)
    if maps is not None:
        all_map_table(draw, entry, maps)
    else:
        map_result_panel(draw, entry, stats, active)
    return entry


def pick_column(page, draw, roles, camp, scope, x0, x1, row_height, scale, callout):
    color = page['accent']
    side = CAMP_NAMES[camp]
    top, btm = 312, 1178
    panel(draw, (x0, top, x1, btm), (9, 16, 27, 219), outline=alpha(color, 66))
    add_frame_trim(page['foreground'], (x0, top, x1, btm), color, page['frame_theme'])
    if roles and roles[0]['count']:
        add_role_ornament(page['foreground'], camp, roles[0]['id'], x1 - 82, top + 20, 67)
    cap = '全员出场率' if scope == 'all' else '榜前 300 本人选用'
    text(draw, (x0 + 16, 348), cap, 31, INK, True, 'lm')
    text(draw, (x0 + 16, 385), f"{sum(role['count'] for role in roles):,} {side}人次",
         22, MUTED, False, 'lm')
    text(draw, (x0 + 18, 416), '名次', 19, MUTED, False, 'lm')
    text(draw, (x0 + 95, 416), '角色', 19, MUTED, False, 'lm')
    text(draw, (x1 - 111, 416), '人次', 19, MUTED, False, 'rm')
    text(draw, (x1 - 14, 416), '占比', 19, MUTED, False, 'rm')
    draw.line((x0 + 15, 434, x1 - 15, 434), fill=alpha(color, 94), width=1)

    compact = row_height < 43
    size = min(41, row_height - 7)
    for index, role in enumerate(roles):
        y = 442 + index * row_height
        box = (x0 + 7, y, x1 - 7, y + row_height - 3)
        cy = y + (row_height - 3) // 2
        rank = role['rank'] if role['count'] > 0 else None
        leading = rank == 1
        medaled = rank is not None and rank <= 3
        fill = (23, 34, 49, 238) if leading else (19, 28, 42, 189 if index % 2 == 0 else 136)
        panel(draw, box, fill, outline=alpha(color, 111 if medaled else 0), radius=8)
        if leading:
            focus_frame(page['foreground'], draw, box, color, 8)
            page['effects'].append({'box': box, 'color': color, 'track': int(scope == 'board')})
        elif medaled:
            page['effects'].append({'box': box, 'color': color, 'kind': 'secondary',
                                    'rank': rank, 'track': int(scope == 'board')})
        text(draw, (x0 + 30, cy), f'{rank:02}' if rank is not None else '—',
             20 if compact else 25, color if medaled else MUTED, True, 'mm')
        icon = portrait(camp, role['id'], size)
        if leading:
            halo_size = size + 8
            add_portrait_halo(page['foreground'], x0 + 66 - halo_size // 2,
                              cy - halo_size // 2, halo_size, color)
        page['foreground'].alpha_composite(icon, (x0 + 66 - size // 2, cy - size // 2))
        is_callout = callout and role['id'] == 13
        fit(draw, (x0 + 95, cy), role['name'], 22 if compact else 28,
            86 if is_callout else 108, INK, leading)
        if is_callout:
            y0 = cy - 12
            tag = (x0 + 161, y0, x0 + 188, y0 + 24)
            panel(draw, tag, (20, 47, 69, 245),
                  outline=(102, 176, 227, 190), radius=4)
            text(draw, (x0 + 175, cy), '新', 15, '#addcff', True, 'mm')
            page['effects'].append({'box': tag, 'color': (125, 204, 248),
                                    'kind': 'secondary', 'rank': 4})
        lane_left, lane_right = x0 + 203, x1 - 172
        draw.rectangle((lane_left, cy - 2, lane_right, cy + 2), fill=(66, 83, 99, 120))
        width = round((lane_right - lane_left) * float(role['percent'] or 0) / scale)
        if width:
            draw.rectangle((lane_left, cy - 2, lane_left + width, cy + 2),
                           fill=alpha(color, 217 if leading else 132))
            if leading:
                draw.line((lane_left, cy - 2, lane_left + width, cy - 2), fill=alpha(color, 246), width=1)
        text(draw, (x1 - 111, cy), f"{role['count']:,}", 19 if compact else 22,
             INK if leading else MUTED, False, 'rm')
        text(draw, (x1 - 14, cy), percent(role['percent']), 20 if compact else 23,
             color if leading else INK, True, 'rm')


def picks_page(page_number, picks, camp, games, map_name=None):
    side = CAMP_NAMES[camp]
    title = map_name or f'{side}角色总榜'
    file = f'{map_name}_追捕出场率' if map_name else title
    entry, draw = plate(page_number, file, title, f'巅峰周报 · {side}出场率',
                        f'{games:,} 场有效对局 · 两套榜单各按本栏人次排名',
                        note='全员计同阵营全部席位。榜前只计对应榜前本人公开有效出场。',
                        map_name=map_name, accent=None if map_name else (HUNTER if camp == 'hunter' else SURVIVOR),
                        camp=camp)
    max_rows = max(len(picks['all']), len(picks['board']))
    row_height = min(56, 731 // max(max_rows, 1))
    scale = max((float(role['percent'] or 0) for rows in picks.values() for role in rows), default=0) or 1
    mid = (LEFT + RIGHT) // 2
    for scope, x0, x1 in (('all', LEFT, mid - 8), ('board', mid + 8, RIGHT)):
        callout = scope == 'all' and camp == 'hunter' and map_name is None
        pick_column(entry, draw, picks[scope], camp, scope, x0, x1, row_height, scale, callout)
    return entry


def methodology_page(data):
    accent = palette(None)
    entry, draw = plate(14, '统计口径', '统计口径', '巅峰周报 · 样本说明',
                        '首夜对局与两套角色榜使用同一批采集数据', accent=accent)
    color = entry['accent']
    date = data['date'].replace('-', '.')
    first = datetime.fromisoformat(data['first']).strftime('%m.%d %H:%M')
    last = datetime.fromisoformat(data['last']).strftime('%m.%d %H:%M')
    minimum = data['performance']['hunter'][0]['minimum_samples']
    cards = (
        ('01', '对局范围', (f"{date} 采集 · {data['public_players']:,} 位榜内玩家公开战绩",
                          f"首夜有效巅峰 2v8 共 {data['matches']:,} 场 · 去重后剔除 AI 对局",
                          f'实际开局 {first} 至 {last}，北京时间')),
        ('02', '追逃胜率', ('该范围每场只计一次，分别统计追捕胜、平局和逃生胜。',
                          '地图分母是本图有效局数，总体分母是四图有效局数。')),
        ('03', '角色出场率', ('全员以该阵营全部出场人次为分母，同场重复角色照计。',
                            '榜前列以对应阵营全服榜前 300 本人公开有效出场为分母。')),
        ('04', '场均表现', (f'使用榜前本人本阵营出场，单项有值满 {minimum} 人次参评。',
                          '均值计入零值。充能与牵制沿用原始值，控制按眩晕计数。')),
    )
    for index, (number, label, copy) in enumerate(cards):
        y = 318 + index * 215
        box = (LEFT, y, RIGHT, y + 188)
        panel(draw, box, outline=alpha(color, 86))
        add_frame_trim(entry['foreground'], box, color, 'survivor', strong=index == 0)
        if index == 0:
            entry['effects'].append({'box': box, 'color': color})
        text(draw, (LEFT + 24, y + 42), number, 23, color, True, 'lm')
        text(draw, (LEFT + 76, y + 42), label, 35, INK, True, 'lm')
        for line, item in enumerate(copy):
            fit(draw, (LEFT + 24, y + 87 + line * 34), item, 24, RIGHT - LEFT - 47, MUTED)
    return entry


def metric_value(value):
    return f'{float(value):.2f}' if value is not None else '—'


def performance_card(entry, draw, box, metric, camp):
    left, top, right, bottom = box
    color = entry['accent']
    width, height = right - left, bottom - top
    panel(draw, box, (10, 17, 27, 233), outline=alpha(color, 105))
    add_frame_trim(entry['foreground'], box, color, entry['frame_theme'])
    text(draw, (left + 20, top + 34), metric['metric'], 31, INK, True, 'lm')
    rows = [row for row in metric['rows'] if row['rank'] is not None and row['rank'] <= 3]
    if not rows:
        text(draw, ((left + right) // 2, top + height // 2), '暂无达标样本', 30, MUTED, False, 'mm')
        return

    tall = height >= 600
    lower_y = bottom - (126 if tall else 106)
    head = top + 67
    leader_box = (left + 13, head, right - 13, lower_y - 13)
    panel(draw, leader_box, (26, 39, 55, 219), outline=alpha(color, 116), radius=13)
    focus_frame(entry['foreground'], draw, leader_box, color, 13)
    entry['effects'].append({'box': leader_box, 'color': color})
    leader = rows[0]
    portrait_size = 292 if tall else 132
    icon = portrait(camp, leader['id'], portrait_size)
    value_right = right - 25
    if tall:
        portrait_left = left + (width - portrait_size) // 2
        add_portrait_halo(entry['foreground'], portrait_left - 12, head - 1, portrait_size + 24, color)
        entry['foreground'].alpha_composite(icon, (portrait_left, head + 10))
        cx = (left + right) // 2
        text(draw, (cx, head + 332), leader['name'], 34, INK, True, 'mm')
        fit(draw, (cx, head + 403), metric_value(leader['mean']), 74, width - 48, color, True, 'mm')
        text(draw, (cx, head + 463), metric['unit'], 22, MUTED, False, 'mm')
        text(draw, (cx, head + 511), f"样本 {leader['samples']:,} 人次", 22, INK, False, 'mm')
        add_role_ornament(entry['foreground'], camp, leader['id'], right - 100, lower_y - 113, 82)
    else:
        add_portrait_halo(entry['foreground'], left + 18, head + 16, portrait_size + 8, color)
        entry['foreground'].alpha_composite(icon, (left + 22, head + 20))
        fit(draw, (value_right, head + 36), leader['name'], 31, 213, INK, True, 'rm')
        fit(draw, (value_right, head + 103), metric_value(leader['mean']), 57, right - left - 162,
            color, True, 'rm')
        text(draw, (value_right, head + 142), metric['unit'], 20, MUTED, False, 'rm')
        text(draw, (value_right, head + 173), f"样本 {leader['samples']:,} 人次", 20, INK, False, 'rm')
        add_role_ornament(entry['foreground'], camp, leader['id'], left + 58, lower_y - 84, 67)

    for i, row in enumerate(rows[1:3]):
        y = lower_y + 22 + 44 * i
        draw.line((left + 20, y - 19, right - 20, y - 19), fill=alpha(color, 53), width=1)
        text(draw, (left + 21, y), f"{row['rank']:02}", 20, MUTED, True, 'lm')
        fit(draw, (left + 56, y), row['name'], 23, 125)
        fit(draw, (right - 135, y), metric_value(row['mean']), 25, 77, INK, True, 'rm')
        text(draw, (right - 20, y), f"{row['samples']:,} 人次", 20, MUTED, False, 'rm')


def performance_page(page_number, stats, camp):
    side = CAMP_NAMES[camp]
    note = '场均含零值，缺失值剔除。牵制沿用原始值。' if camp == 'survivor' else '场均含零值，缺失值剔除。重复击倒可累计。'
    title = f'榜前{side}表现之最'
    minimum = stats[0]['minimum_samples']
    entry, draw = plate(page_number, f'{side}表现', title, f'巅峰周报 · {side}表现',
                        f'榜前本人本阵营 · 单项有效记录满 {minimum} 人次参评',
                        note=note, accent=HUNTER if camp == 'hunter' else SURVIVOR, camp=camp)
    for i, metric in enumerate(stats):
        x = LEFT + 431 * (i % 2)
        y = 315 + (435 * (i // 2) if camp == 'survivor' else 0)
        height = 417 if camp == 'survivor' else 808
        performance_card(entry, draw, (x, y, x + 415, y + height), metric, camp)
    return entry


def render_data_pages(data):
    """Build the 14 independent outcome, pick-rate, methodology, and performance plates."""
    overall, maps = data['overall'], data['maps']
    result = [win_page(3, overall['outcomes'], maps=maps)]
    for i, map_data in enumerate(maps, 4):
        result.append(win_page(i, map_data['outcomes'], map_name=map_data['name']))
    for i, camp in enumerate(('hunter', 'survivor'), 8):
        result.append(picks_page(i, overall['picks'][camp], camp, overall['outcomes']['games']))
    for i, map_data in enumerate(maps, 10):
        result.append(picks_page(i, map_data['picks'], 'hunter', map_data['outcomes']['games'], map_data['name']))
    result.append(methodology_page(data))
    for i, camp in enumerate(('hunter', 'survivor'), 15):
        result.append(performance_page(i, data['performance'][camp], camp))
    return result
