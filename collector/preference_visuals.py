"""Equal-player-weight common-role choices for each daily top-300 board."""
from poster_visuals import Canvas, CAMPS, delta_text


def render_preferences(summary, camp, font_path, bold_path, art):
    if summary.get('board_usage'):
        return render_board_usage(summary, camp, font_path, bold_path, art)
    c = Canvas(font_path, bold_path)
    weekly = summary.get('report_type') == 'weekly_cumulative'
    accent = '#ffb778' if camp == 'hunter' else '#80e4c4'
    preferences = summary['player_preferences']
    comparison = preferences.get('comparison', {})
    data = preferences[camp]
    roles = [r for r in data['roles'] if r['exact_votes']['numerator'] > 0]
    zeros = [r for r in data['roles'] if r['exact_votes']['numerator'] == 0]
    if not roles or len(roles) > 16:
        raise ValueError('常用角色人数或行数变化，需要重新安排完整可读布局')
    text, d = c.text, c.draw
    text(76,145,'逃出惊魂夜 · 榜前选择',27,accent,face='display')
    text(889,145,summary['snapshot_date'].replace('-','.'),25,c.muted,True,'rt')
    title = '榜前'+CAMPS[camp]+'常用角色'
    c.headline(73,201,title,70)
    subtitle = (f"本次前{data['board_players']}  ·  本人本阵营记录" if weekly else
                f"{CAMPS[camp]}巅峰榜前{data['board_players']}  ·  本人本阵营战绩")
    subtitle_box = text(78,285,subtitle,26,c.muted)
    comparison_box = text(889,287,comparison.get('label','暂无上期对比'),24,accent,True,'rt')
    if comparison_box[0]-subtitle_box[2] < 24:
        raise ValueError('常用角色对比日期与副标题间距不足')
    for index, (number, label) in enumerate(((data['eligible_players'], '有效参与人数'),
                                           (data['private_players'], '无公开归档' if weekly else '未公开人数'),
                                           (data['insufficient_players'], '公开但样本不足'))):
        x = 74 + index*279
        c.panel((x,331,x+260,420),style=('brass','paper','ghost')[index])
        value_box = text(x+22,352,str(number),31,accent if index==0 else c.ink,True)
        label_box = text(x+22,389,label,20,c.muted)
    text(80,439,f"至少{preferences['minimum_matches']}场有效样本，每人1票；最多角色并列时平分。",23,c.muted)
    c.panel((73,480,893,1110), style='pipe' if camp=='survivor' else 'brass')
    columns = (((94,'名次','mt'),(184,'角色','lt'),(663,'偏好票','rt'),(883,'票占比','rt'))
               if weekly else ((94,'名次','mt'),(184,'角色','lt'),(526,'偏好票','rt'),
                               (663,'票占比','rt'),(764,'升降','rt'),(883,'票差','rt')))
    for x, label, anchor in columns:
        text(x,495,label,23,accent if label=='票占比' else c.muted,anchor=anchor,face='display')
    d.line((82,530,883,530),fill='#8f8a68',width=2)
    row_height = 568/len(roles)
    checks=[]
    for index,role in enumerate(roles):
        top = 536 + index*row_height
        cy = top+row_height/2
        if role['rank']<=3:
            d.rectangle((80,top+1,886,top+row_height-1),fill='#3b332b' if camp=='hunter' else '#203f3a')
        elif index%2:
            d.rectangle((80,top+1,886,top+row_height-1),fill='#142c32')
        c.role_frame((80,top+1,886,top+row_height-1),camp,[role['hero_id']],compact=True,
                     ornament_slot=(403,top+5,435,top+row_height-5))
        rank_box=text(98,cy,f"{role['rank']:02}",21,accent if role['rank']<=3 else c.muted,True,'mm')
        ah = min(48,int(row_height)-2)
        portrait_box=c.art(art[f"{camp}:{role['hero_id']}"]['icon'],(124,cy-ah/2,48,ah),trim=True)
        name_box=text(184,cy,role['name'],28,c.ink,role['rank']<=3,'lm',max_width=218)
        vote=role['display_votes'].rstrip('0').rstrip('.')
        vote_box=text(663 if weekly else 526,cy,vote,26,c.muted,anchor='rm',max_width=130 if weekly else 83)
        rate_box=text(883 if weekly else 663,cy,role['vote_rate_percent']+'%',32,accent if role['rank']<=3 else c.ink,True,'rm',max_width=160 if weekly else 119)
        rank_change_box, rate_change_box = None, None
        column_boxes = [name_box,vote_box,rate_box]
        if not weekly:
            rank_delta,rate_delta,rank_color,rate_color=delta_text(role)
            rank_change_box=text(764,cy,rank_delta,24,rank_color,True,'rm',max_width=83)
            rate_change_box=text(883,cy,rate_delta,24,rate_color,True,'rm',max_width=102)
            column_boxes.extend((rank_change_box,rate_change_box))
        if any(right[0]-left[2] < 10 for left,right in zip(column_boxes,column_boxes[1:])):
            raise ValueError('常用角色数据列间距不足')
        if portrait_box[3]-portrait_box[1] <= rank_box[3]-rank_box[1]:
            raise ValueError('偏好图头像必须大于名次数字')
        checks.append({'hero_id':role['hero_id'],'avatar_height':portrait_box[3]-portrait_box[1],
                       'rank_digit_height':rank_box[3]-rank_box[1], 'avatar_box':portrait_box,
                       'rank_box':rank_box,'name_box':name_box,'vote_box':vote_box,'rate_box':rate_box,
                       'rank_change_box':rank_change_box,'rate_change_box':rate_change_box})
        if index<len(roles)-1:
            d.line((184,top+row_height,883,top+row_height),fill='#354c49',width=1)
    for x in ((520,690) if weekly else (438,539,675,775)):
        d.line((x,493,x,1104),fill='#344b49',width=1)
    text(79,1125,f"另有{len(zeros)}个角色本期0票；0票不等于无人使用。",23,c.ink,True)
    text(79,1160,'票占比 = 角色分得票数 ÷ 有效参与人数。历次本人记录去重。' if weekly else
         '票占比 = 角色分得票数 ÷ 有效参与人数。票差单位为百分点。',21,c.muted)
    c.footer(summary,(7 if camp=='hunter' else 8) if summary.get('page_count', 4)>=9 else
                     (6 if camp=='hunter' else 7),accent)
    c.image.info['avatar_scale_checks']=checks
    c.image.info['preferences_visible_roles']=[r['hero_id'] for r in roles]
    c.image.info['preferences_zero_vote_roles']=[r['hero_id'] for r in zeros]
    c.image.info['preference_title']=title
    c.image.info['preference_comparison_label']=comparison.get('label','暂无上期对比')
    c.image.info['preference_header_checks']={'subtitle_box':subtitle_box,'comparison_box':comparison_box}
    return c.image


def render_board_usage(summary, camp, font_path, bold_path, art):
    c = Canvas(font_path, bold_path)
    text, d = c.text, c.draw
    accent = '#ffb778' if camp == 'hunter' else '#80e4c4'
    data = summary['board_usage'][camp]
    roles = data['roles']
    if not roles or len(roles) > 27:
        raise ValueError('榜前使用量角色数超出完整可读版面')
    dense = len(roles) > 16
    text(76, 145, '逃出惊魂夜 · 榜前使用量', 27, accent, face='display')
    text(889, 145, summary['snapshot_date'].replace('-', '.'), 25, c.muted, True, 'rt')
    c.headline(73, 194, '榜前' + CAMPS[camp] + '角色使用量', 66)
    period = '本周' if summary.get('collection_scope') == 'collection_week' else '历次'
    text(78, 272, period + '榜前 · 本人本阵营 · 玩家+对局去重 · 1场即计', 23, c.muted, max_width=808)
    for index, (value, label) in enumerate((
            (data['board_players'], period + '上榜人数'),
            (data['players_with_samples'], '有有效样本人数'),
            (data['sample_picks'], '本人有效出场次数'))):
        x = 70 + index * 280
        c.panel((x, 310, x + 260, 399), style=('brass', 'paper', 'ghost')[index])
        text(x + 22, 331, f'{value:,}', 30, accent if index == 2 else c.ink, True)
        text(x + 22, 367, label, 20, c.muted)
    table_top, heading_y, rule_y, rows_top, rows_bottom = (
        (409, 420, 452, 460, 1208) if dense else (418, 431, 462, 468, 1152))
    c.panel((68, table_top, 896, rows_bottom + 7), style='pipe' if dense else 'brass')
    for x, label, anchor in ((82, '名次', 'lt'), (180, '角色', 'lt'),
                             (663, '使用次数', 'rt'), (883, '使用占比', 'rt')):
        text(x, heading_y, label, 21 if label == '名次' else 22, c.muted, anchor=anchor, face='display')
    d.line((78, rule_y, 887, rule_y), fill='#a08c60', width=2)
    row_height = (rows_bottom - rows_top) / len(roles)
    checks = []
    for index, role in enumerate(roles):
        top = rows_top + index * row_height
        center = top + row_height / 2
        is_top = role['rank'] <= 3
        if is_top:
            d.rectangle((77, top + 1, 887, top + row_height - 1), fill='#3b332b' if camp == 'hunter' else '#203f3a')
        elif index % 2:
            d.rectangle((77, top + 1, 887, top + row_height - 1), fill='#142c32')
        c.role_frame((78, top + 1, 887, top + row_height - 1), camp, [role['hero_id']], compact=True,
                     ornament_slot=(403, top + 3, 435, top + row_height - 3))
        rank_box = text(95, center, f"{role['rank']:02}", 20 if dense else 22,
                        accent if is_top else c.muted, True, 'mm')
        avatar_height = min(48, int(row_height))
        avatar_box = c.art(art[f"{camp}:{role['hero_id']}"]['icon'],
                           (120, center - avatar_height / 2, 48, avatar_height), trim=True)
        name_box = text(180, center, role['name'], 25 if dense else 29,
                        c.ink, is_top, 'lm', max_width=218)
        text(663, center, f"{role['picks']:,}", 25, c.muted, anchor='rm', max_width=130)
        text(883, center, role['usage_rate_percent'] + '%', 29 if dense else 34,
             accent if is_top else c.ink, True, 'rm', max_width=160)
        if avatar_box[3] - avatar_box[1] <= rank_box[3] - rank_box[1]:
            raise ValueError('榜前使用量头像小于名次字号')
        checks.append({'hero_id': role['hero_id'], 'picks': role['picks'],
                       'usage_rate_percent': role['usage_rate_percent'], 'avatar_box': avatar_box,
                       'rank_box': rank_box, 'name_box': name_box})
        if index < len(roles) - 1:
            d.line((180, top + row_height, 884, top + row_height), fill='#324b49', width=1)
    for x in (520, 690):
        d.line((x, heading_y - 2, x, rows_bottom), fill='#344b49', width=1)
    if not dense:
        text(79, 1164, '使用占比 = 角色使用次数 ÷ 本阵营榜前本人有效出场次数。', 20, c.muted)
    c.footer(summary, 7 if camp == 'hunter' else 8, accent, header_page=dense)
    c.image.info['usage_layout_checks'] = checks
    c.image.info['usage_visible_roles'] = [role['hero_id'] for role in roles]
    c.image.info['usage_title'] = '榜前' + CAMPS[camp] + '角色使用量'
    return c.image
