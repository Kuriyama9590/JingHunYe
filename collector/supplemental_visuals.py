"""Supplemental battle statistics using the approved publication skin."""
from poster_visuals import Canvas


def short_name(name):
    return name.split('（', 1)[0]


def role_title(name):
    return name.split('（', 1)[1].rstrip('）') if '（' in name else name


def header(c, summary, title, subtitle, accent):
    c.text(76, 145, '逃出惊魂夜 · 巅峰战局', 27, accent, face='display')
    c.text(889, 145, summary['snapshot_date'].replace('-', '.'), 25, c.muted, True, 'rt')
    c.headline(73, 207, title, 72)
    c.text(78, 294, subtitle, 25, c.muted)


def render_hunter_pairs(summary, font_path, bold_path, art):
    c = Canvas(font_path, bold_path)
    accent = '#ffb778'
    data = summary['supplemental_statistics']['hunter_pairs']
    header(c, summary, '追捕热门搭档', '同场追捕组合  ·  使用次数 TOP 3', accent)
    checks = []
    for index, pair in enumerate(data['top_three']):
        y = 349 + index * 244
        c.panel((74, y, 892, y + 221), style=('brass', 'hazard', 'pipe')[index], outline='#a68e69')
        if summary.get('template_version', 0)>=7:
            c.role_frame((74,y,892,y+221),'hunter',pair['hero_ids'])
        c.text(97, y + 21, f"TOP {pair['rank']:02}", 28, accent, face='display')
        portraits = []
        for k, hero in enumerate(pair['hero_ids']):
            portraits.append(c.art(art[f'hunter:{hero}']['icon'], (100 + k * 178, y + 69, 139, 132), trim=True))
        c.text(259, y + 130, '+', 27, c.brass, True, 'mm')
        name = ' + '.join(short_name(n) for n in pair['names'])
        title_box = c.text(443, y + 26, name, 37, c.ink, True, max_width=418, face='display')
        c.text(443, y + 70, ' + '.join(role_title(n) for n in pair['names']),
               21, c.muted, max_width=418)
        value_box = c.text(443, y + 102, f"{pair['matches']:,}", 47, accent, True)
        c.text(858, y + 116, '场', 26, c.muted, anchor='rt')
        c.draw.line((444, y + 155, 858, y + 155), fill='#56655d', width=1)
        c.text(444, y + 173, '组合占比', 24, c.muted)
        rate_box = c.text(858, y + 169, pair['match_rate_percent'] + '%', 31, c.ink, True, 'rt')
        if min(title_box[0], value_box[0]) - portraits[1][2] < 20:
            raise ValueError('组合头像与数值间距不足')
        checks.append({'value_top_padding': value_box[1]-y,
                       'label_bottom_padding': y+221-rate_box[3]})
    c.text(79, 1112, f"{data['sample_matches']:,} 场有效对局  ·  每场只计一组搭档", 27, c.ink, True)
    c.text(79, 1152, '组合不分前后；占比 = 组合场次 ÷ 有效对局数。', 22, c.muted)
    c.footer(summary, 4, accent)
    c.image.info['metric_layout_checks'] = checks
    return c.image


def render_survivor_metrics(summary, font_path, bold_path, art):
    c = Canvas(font_path, bold_path)
    accent = '#80e4c4'
    data = summary['supplemental_statistics']['survivor_metrics']
    picks = data.get('full_field_picks', data['sample_picks'])
    board_scope = data.get('scope') == 'historical_board_players_own_camp'
    period = '本周' if summary.get('collection_scope') == 'collection_week' else '历次'
    header(c, summary, '榜前逃生表现之最' if board_scope else '逃生表现之最',
           f"{period}榜前本人本阵营 · {picks:,} 人次有字段" if board_scope else
           f"{picks:,} 全字段逃生人次  ·  四项角色场均表现" if summary.get('report_type')=='weekly_cumulative' else
           f"{picks:,} 逃生人次  ·  四项角色场均表现", accent)
    checks = []
    compact = summary.get('template_version', 0)>=8
    titles = {'charge': '平均充能最多', 'kite': '平均牵制最多',
              'rescue': '平均救援最多', 'control': '平均控制最多'}
    for index, key in enumerate(('charge', 'kite', 'rescue', 'control')):
        metric = data['metrics'][key]
        leader = metric['leader']
        if len(metric['leaders']) > 1:
            raise ValueError('并列表现冠军需要扩展卡片布局；没有隐藏并列角色')
        x, y = 74 + index % 2 * 418, 349 + index // 2 * (355 if compact else 370)
        height = 330 if compact else 345
        c.panel((x, y, x + 398, y + height), style=('pipe', 'ghost', 'paper', 'wood')[index])
        if leader is not None and summary.get('template_version', 0)>=7:
            c.role_frame((x,y,x+398,y+height),'survivor',[leader['hero_id']])
        c.text(x + 22, y + 25, titles[key], 33, accent, face='display')
        if leader is None:
            c.text(x + 199, y + height // 2, '暂无达标角色', 30, c.muted, anchor='mm')
            continue
        c.art(art[f"survivor:{leader['hero_id']}"]['icon'], (x + 19, y + 82, 169, 160 if compact else 166), trim=True)
        value_box = c.text(x + 374, y + (110 if compact else 114), leader['average'], 51, c.ink, True, 'rt', max_width=177)
        c.text(x + 374, y + (179 if compact else 187), metric['unit'], 21, c.muted, anchor='rt', max_width=176)
        line_y = y + (244 if compact else 258)
        c.draw.line((x + 23, line_y, x + 375, line_y), fill='#58695e', width=1)
        name = short_name(leader['name']) + ' · ' + role_title(leader['name'])
        c.text(x + 199, y + (258 if compact else 271), name, 31, c.ink, True, 'mt', max_width=350)
        sample_box = c.text(x + 199, y + (298 if compact else 311), f"样本 {leader['observed_picks']:,} 人次", 20, c.muted, anchor='mt')
        checks.append({'value_top_padding': value_box[1]-y,
                       'label_bottom_padding': y+height-sample_box[3]})
    if compact:
        performance_comment(c, summary, 'survivor', accent)
        c.text(79, 1159, '牵制单位待确认，控制按眩晕计数；均值含零，缺失不补零。', 20, c.muted)
    else:
        c.text(79, 1104, '均值含零值；充能、牵制沿用游戏原始值。', 24, c.ink, True)
        control_note = ('控制按事件计次' if summary['supplemental_statistics']['metric_semantics_version']=='full-response-per-pick-v1' else '控制按眩晕计数')
        c.text(79, 1147, '牵制单位待确认；' + control_note + '。样本量见卡片。', 22, c.muted)
    c.footer(summary, 5, accent)
    c.image.info['metric_layout_checks'] = checks
    return c.image


def render_hunter_metrics(summary, font_path, bold_path, art):
    c = Canvas(font_path, bold_path)
    accent = '#ffb778'
    data = summary['supplemental_statistics']['hunter_metrics']
    picks = data.get('full_field_picks', data['sample_picks'])
    board_scope = data.get('scope') == 'historical_board_players_own_camp'
    period = '本周' if summary.get('collection_scope') == 'collection_week' else '历次'
    header(c, summary, '榜前追捕表现之最' if board_scope else '追捕表现之最',
           f"{period}榜前本人本阵营 · {picks:,} 人次有字段" if board_scope else
           f"{picks:,} 全字段追捕人次  ·  两项角色场均表现" if summary.get('report_type')=='weekly_cumulative' else
           f"{picks:,} 追捕人次  ·  两项角色场均表现", accent)
    titles = {'hit': '平均命中最多', 'knockdown': '平均击倒最多'}
    checks = []
    for index, key in enumerate(('hit', 'knockdown')):
        metric = data['metrics'][key]
        if len(metric['leaders']) > 1:
            raise ValueError('追捕表现存在并列冠军，需要扩展完整展示布局')
        leader = metric['leader']
        x, y = 74 + index * 418, 349
        c.panel((x, y, x + 398, 1032), style=('hazard', 'wood')[index])
        if leader is not None:
            c.role_frame((x, y, x + 398, 1032), 'hunter', [leader['hero_id']])
        c.text(x + 22, y + 28, titles[key], 33, accent, face='display')
        if leader is None:
            c.text(x + 199, y + 342, '暂无达标角色', 30, c.muted, anchor='mm')
            continue
        c.art(art[f"hunter:{leader['hero_id']}"]['icon'], (x + 46, y + 79, 306, 278), trim=True)
        name = short_name(leader['name']) + ' · ' + role_title(leader['name'])
        c.text(x + 199, y + 375, name, 31, c.ink, True, 'mt', max_width=350)
        value_box = c.text(x + 199, y + 431, leader['average'], 80, c.ink, True, 'mt', max_width=354)
        c.text(x + 199, y + 520, metric['unit'], 23, c.muted, anchor='mt')
        sample_box = c.text(x + 199, y + 555, f"样本 {leader['observed_picks']:,} 人次", 20, c.muted, anchor='mt')
        label = '命中' if key=='hit' else '击倒'
        c.text(x + 199, y + 583, f"累计{label} {leader['total']:,} 次", 20, c.muted, anchor='mt')
        c.draw.line((x + 22, y + 614, x + 376, y + 614), fill='#706951', width=1)
        for reference_index, role in enumerate(metric['roles'][1:3]):
            if role['rank'] is None:
                break
            reference = f"{role['rank']:02} {role_title(role['name'])} {role['average']} · {role['observed_picks']:,}人次"
            c.text(x + 22, y + 625 + reference_index * 26, reference, 20, c.muted, max_width=306)
        checks.append({'value_top_padding': value_box[1] - y,
                       'label_bottom_padding': 1032 - sample_box[3]})
    performance_comment(c, summary, 'hunter', accent)
    c.text(79, 1159, '均值含零，缺失不补零；同一逃生者重复击倒会累计。', 20, c.muted)
    c.footer(summary, 6, accent)
    c.image.info['metric_layout_checks'] = checks
    return c.image


def performance_comment(c, summary, camp, accent):
    value = summary['performance_comments'][camp]
    c.panel((74, 1085, 892, 1147), style='ghost' if camp=='survivor' else 'hazard')
    if value:
        c.text(483, 1098, value, 40, accent, True, 'mt', max_width=780, face='display')
    c.image.info['performance_comment'] = value
