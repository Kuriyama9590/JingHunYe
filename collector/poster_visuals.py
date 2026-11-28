"""Game-themed 3:4 publication skin with a compact comparison ledger."""
import math
import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
SIZE = (1080, 1440)
SAFE_BOX = (64, 140, 900, 1216)
DECOR_DIR = ROOT / 'collector/data/poster_decor'
DISPLAY_FONT = ROOT / 'collector/data/poster_fonts/ZCOOLKuaiLe-Regular.ttf'
CAMPS = {'hunter': '追捕', 'survivor': '逃生'}


class Canvas:
    ink, muted, brass = '#f4eddb', '#b2c3bf', '#9b8c68'

    def __init__(self, font_path, bold_path, *, background=None):
        with Image.open(background or DECOR_DIR / 'night_border_v1.png') as source:
            self.image = ImageOps.fit(source.convert('RGB'), SIZE, method=Image.Resampling.LANCZOS)
        self.draw = ImageDraw.Draw(self.image)
        self.font_path, self.bold_path = Path(font_path), Path(bold_path)
        self.content_bounds, self.fonts = [], {}
        self.role_frame_checks = []
        self.corner = Image.open(DECOR_DIR / 'brass_corner_v1.png').convert('RGBA')

    def check_bounds(self, box, label):
        if box[0] < SAFE_BOX[0] or box[1] < SAFE_BOX[1] or box[2] > SAFE_BOX[2] or box[3] > SAFE_BOX[3]:
            raise ValueError(f'关键信息超出抖音安全区域：{label} {box}')
        self.content_bounds.append(tuple(box))

    def font(self, size, bold=False, face='body'):
        path = DISPLAY_FONT if face == 'display' else self.bold_path if bold else self.font_path
        key = (str(path), int(size), bold)
        if key not in self.fonts:
            selected = ImageFont.truetype(str(path), int(size))
            try:
                axes = selected.get_variation_axes()
                selected.set_variation_by_axes([850 if bold else 500] + [a['default'] for a in axes[1:]])
            except OSError:
                pass
            self.fonts[key] = selected
        return self.fonts[key]

    def text(self, x, y, value, size=28, color=None, bold=False, anchor='lt', max_width=None, face='body'):
        value = str(value)
        selected = self.font(size, bold, face)
        while max_width and self.draw.textlength(value, font=selected) > max_width:
            size -= 1
            if size < 20:
                raise ValueError('文字过长，无法保持可读性：' + value)
            selected = self.font(size, bold, face)
        box = self.draw.textbbox((x, y), value, font=selected, anchor=anchor)
        self.check_bounds(box, value)
        self.draw.text((x, y), value, font=selected, fill=color or self.ink, anchor=anchor)
        return box

    def headline(self, x, y, value, size, color=None, width=808):
        f = self.font(size, True, 'display')
        while self.draw.textlength(value, font=f) > width:
            size -= 1
            f = self.font(size, True, 'display')
        for dx, dy in ((5, 6), (0, 0)):
            self.check_bounds(self.draw.textbbox((x + dx, y + dy), value, font=f, anchor='lt', stroke_width=2), value)
            self.draw.text((x + dx, y + dy), value, font=f, anchor='lt', fill='#1a3437' if dx else color or self.ink,
                           stroke_width=2, stroke_fill='#07151c')

    def art(self, image, box, critical=True, trim=False):
        if trim:
            bounds = image.getchannel('A').point(lambda value: 255 if value > 10 else 0).getbbox()
            if bounds:
                image = image.crop(bounds)
        x, y, w, h = map(int, box)
        fitted = ImageOps.contain(image, (w, h), Image.Resampling.LANCZOS)
        left, top = x + (w - fitted.width) // 2, y + (h - fitted.height) // 2
        if critical:
            self.check_bounds((left, top, left + fitted.width, top + fitted.height), '角色头像')
        self.image.paste(fitted, (left, top), fitted)
        return left, top, left + fitted.width, top + fitted.height

    def panel(self, box, fill=(15, 30, 36, 242), outline=None, radius=12, bolts=True, style='brass',
              brass_corners=None):
        x0, y0, x1, y1 = map(int, box)
        w, h = x1 - x0, y1 - y0
        cut = min(13, max(5, h // 8))
        palettes = {'paper': ((44, 42, 33, 246), '#b4a277'),
                    'wood': ((22, 32, 31, 246), '#8a7651'),
                    'hazard': ((25, 29, 30, 246), '#c0a86a'),
                    'ghost': ((14, 35, 38, 238), '#75b7a7')}
        if style in palettes:
            fill, style_outline = palettes[style]
            outline = outline or style_outline
        points = [(cut, 0), (w - cut, 0), (w, cut), (w, h - cut), (w - cut, h),
                  (cut, h), (0, h - cut), (0, cut)]
        mask = Image.new('L', (w + 1, h + 1))
        ImageDraw.Draw(mask).polygon(points, fill=255)
        layer = Image.new('RGBA', (w + 1, h + 1))
        d = ImageDraw.Draw(layer)
        for yy in range(h + 1):
            lift = int(10 * (1 - yy / max(1, h)))
            d.line((0, yy, w, yy), fill=tuple(min(255, v + lift) for v in fill[:3]) + (fill[3],))
        layer.putalpha(Image.composite(layer.getchannel('A'), Image.new('L', layer.size), mask))
        d = ImageDraw.Draw(layer)
        d.line(points + [points[0]], fill=outline or '#657269', width=2)
        d.line((cut + 3, 4, w - cut - 3, 4), fill='#a29169', width=1)
        d.line((cut + 4, h - 4, w - cut - 3, h - 4), fill='#203538', width=2)
        if bolts:
            for xx, yy in ((9, 9), (w - 9, 9), (9, h - 9), (w - 9, h - 9)):
                d.ellipse((xx - 3, yy - 3, xx + 3, yy + 3), fill='#aa9565', outline='#26383b')
                d.line((xx - 2, yy, xx + 2, yy), fill='#26383b', width=1)
        if style == 'pipe':
            d.line(points + [points[0]], fill='#253b3a', width=8, joint='curve')
            d.line(points + [points[0]], fill='#6d9487', width=4, joint='curve')
            d.line((cut+2, 3, w-cut-2, 3), fill='#c0baa0', width=1)
        elif style == 'paper':
            for xx in range(cut+8, w-cut-12, 17):
                d.line((xx, h-1, xx+5, h-5, xx+10, h-2), fill='#93835e', width=1)
            d.polygon([(w-28,2),(w-3,2),(w-3,27)], fill='#8e805c')
            d.line((w-28,2,w-3,27), fill='#c9b78b', width=1)
            d.ellipse((w-25,h-22,w-10,h-7), fill='#764a43', outline='#a27355')
        elif style == 'wood':
            d.line(points+[points[0]], fill='#594d39', width=8, joint='curve')
            d.line((cut,3,w-cut,3), fill='#a28a5f', width=2)
            for yy in (h-6,h-3):
                d.line((cut+8,yy,w-cut-8,yy),fill='#8e7954',width=1)
            for yy in range(22,h-17,19):
                d.line((4,yy,7,yy+9),fill='#b49a6c',width=1)
                d.line((w-7,yy+3,w-4,yy+12),fill='#786544',width=1)
        elif style == 'hazard':
            for xx in range(cut+11,min(w-20,130),17):
                d.polygon([(xx,3),(xx+6,3),(xx+1,9),(xx-5,9)],fill='#b9a05f')
                d.polygon([(w-xx,h-3),(w-xx-6,h-3),(w-xx-1,h-9),(w-xx+5,h-9)],fill='#b9a05f')
        elif style == 'ghost':
            d.line((cut+7,7,w-cut-7,7),fill='#649f94',width=1)
            for xx, sign in ((3,1),(w-3,-1)):
                d.line((xx,18,xx+sign*8,27,xx+sign*5,38,xx+sign*12,45),fill='#9de9d0',width=1)
                d.line((xx+sign*8,27,xx+sign*14,24),fill='#699d94',width=1)
        self.image.paste(layer, (x0, y0), layer)
        if style == 'brass':
            size, offset = brass_corners or ((48,8) if w<350 else (72,22) if h<200 else (80,24))
            corner = self.corner.resize((size,size),Image.Resampling.LANCZOS)
            for right,bottom in ((False,False),(True,False),(False,True),(True,True)):
                piece=corner
                if right:piece=piece.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                if bottom:piece=piece.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                self.image.paste(piece,(x1-size+offset if right else x0-offset,
                                        y1-size+offset if bottom else y0-offset),piece)
        elif style == 'pipe':
            self.valve(x1-1,y0+15,9)
            self.valve(x0+1,y1-15,7)

    def valve(self,x,y,r):
        d=self.draw
        d.ellipse((x-r,y-r,x+r,y+r),fill='#293f3c',outline='#b2a777',width=2)
        for angle in range(0,360,60):
            a=math.radians(angle)
            d.line((x,y,x+math.cos(a)*(r-2),y+math.sin(a)*(r-2)),fill='#9f9c78',width=1)
        d.ellipse((x-2,y-2,x+2,y+2),fill='#c9b988')

    def role_frame(self, box, camp, hero_ids, compact=False, **decoration_layout):
        from role_frame_decor import decorate_role_frame
        decorate_role_frame(self, box, camp, hero_ids, compact=compact, **decoration_layout)
        self.role_frame_checks.append({'camp': camp, 'hero_ids': list(hero_ids),
                                       'box': list(box), 'compact': compact})

    def gauge(self, x, y, r, accent):
        d = self.draw
        d.ellipse((x-r, y-r, x+r, y+r), fill='#725a3e', outline='#b09d70', width=2)
        d.ellipse((x-r+5, y-r+5, x+r-5, y+r-5), fill='#152a30', outline='#293b3d', width=3)
        for index in range(9):
            angle = math.radians(145 + index * 31)
            a, b = r - 10, r - 15
            d.line((x+math.cos(angle)*a, y+math.sin(angle)*a,
                    x+math.cos(angle)*b, y+math.sin(angle)*b), fill='#bbaa7a', width=2)
        d.line((x-8, y+9, x+14, y-12), fill=accent, width=3)
        d.ellipse((x-3, y-3, x+3, y+3), fill='#d7c68f')

    def tape(self, box, color='#a2905b'):
        x0, y0, x1, y1 = map(int, box)
        self.draw.rectangle(box, fill='#13292d')
        for x in range(x0, x1 - 12, 24):
            self.draw.polygon([(x,y1),(x+8,y0),(x+17,y0),(x+9,y1)], fill=color)

    def footer(self, summary, page, accent, header_page=False, page_is_absolute=False):
        total = summary.get('page_count', 4)
        if total in (10, 15) and summary.get('report_type') == 'weekly_cumulative' and page > 1 and not page_is_absolute:
            page += 1
        if header_page:
            self.text(650, 149, f'{page:02} / {total:02}', 18, self.muted, anchor='rt')
        else:
            self.draw.line((74, 1187, 890, 1187), fill='#6c775f', width=1)
            label = ('排版测试 · 数字无效' if summary.get('preview_only') else
                     '逃出惊魂夜 · 巅峰2v8周报' if summary.get('report_type') == 'weekly_cumulative' else
                     '逃出惊魂夜 · 巅峰2v8日报')
            self.text(75, 1192, label, 20, self.muted)
            self.text(889, 1192, f'{page:02} / {total:02}', 20, accent, anchor='rt')
        if summary.get('preview_only'):
            self.panel((170, 615, 810, 710), fill=(4,10,15,250))
            self.text(490, 660, '排版测试 · 数字无效', 46, '#ffcf8a', True, 'mm')
        self.image.info['critical_bounds'] = self.content_bounds
        self.image.info['role_frame_checks'] = self.role_frame_checks


def header_art(c, summary, camp, art):
    roles = summary['sides'][camp]['roles'][:3]
    boxes = []
    for index in (2, 0, 1):
        if index < len(roles):
            x, y, size = [(690,210,72),(745,184,102),(817,217,68)][index]
            boxes.append(c.art(art[f"{camp}:{roles[index]['hero_id']}"]['icon'],
                               (x,y,size,size), critical=False))
    return boxes


def delta_text(role):
    if role.get('change_status') == 'new':
        return '新', '—', '#e6c582', '#9aaca9'
    if role.get('change_status') != 'compared':
        return '—', '—', '#829993', '#829993'
    rank, rate = role['rank_change'], Decimal(role['rate_change_pp'])
    rank_label = ('↑' + str(rank)) if rank > 0 else ('↓' + str(-rank)) if rank < 0 else '—'
    rate_label = ('+' if rate > 0 else '') + f'{rate:.2f}'
    color = lambda value: '#88e3b5' if value > 0 else '#f09183' if value < 0 else '#9aaca9'
    return rank_label, rate_label, color(rank), color(rate)


def render(summary, camp, font_path, bold_path, art):
    roles = summary['sides'][camp]['roles']
    weekly = summary.get('report_type') == 'weekly_cumulative'
    if len(roles) > 27:
        raise ValueError('角色超过27个，需要扩展布局；未截断榜单')
    c = Canvas(font_path, bold_path)
    d, text = c.draw, c.text
    accent = '#ffb778' if camp == 'hunter' else '#80e4c4'
    text(75,145,'逃出惊魂夜',28,accent,face='display')
    text(890,145,summary['snapshot_date'].replace('-','.'),26,c.muted,True,'rt')
    c.headline(73,194,CAMPS[camp]+'巅峰榜',66)
    scope = '本周全场出场率' if summary.get('collection_scope') == 'collection_week' else '累计角色出场率'
    text(76,272,'2v8 · '+scope if weekly else '2v8 · 角色出场率',25,c.muted)
    comparison_box=text(650,273,summary.get('comparison',{}).get('label','暂无上期对比'),23,accent,anchor='rt')
    header_checks=[]
    for portrait_box in header_art(c,summary,camp,art):
        gap=portrait_box[0]-comparison_box[2]
        if gap<24:
            raise ValueError('页眉头像与对比日期间距不足')
        header_checks.append({'comparison_box':comparison_box,'portrait_box':portrait_box,
                              'horizontal_gap':gap})
    metric_checks=[]
    for index,(value,label) in enumerate([(summary['match_count'],'有效对局'),
            (summary['sides'][camp]['sample_picks'],'阵营出场人次'),(len(roles),'有样本角色')]):
        x=70+index*280
        c.panel((x,310,x+260,399), outline='#827c61', style=('brass','pipe','paper')[index])
        value_box=text(x+22,331,f'{value:,}',29,accent if index==1 else c.ink,True)
        label_box=text(x+22,367,label,20,c.muted)
        if value_box[1]-310<18 or 399-label_box[3]<10:
            raise ValueError('指标文字与框线之间的留白不足')
        metric_checks.append({'value_top_padding':value_box[1]-310,'label_bottom_padding':399-label_box[3]})
    dense=camp=='survivor'
    table_top,heading_y,rule_y,rows_top,rows_bottom=(409,420,452,460,1208) if dense else (418,431,462,468,1152)
    c.panel((68,table_top,896,rows_bottom+7), outline='#8e8a65',style='pipe' if dense else 'brass')
    columns = ([(82,'名次','lt'),(180,'角色','lt'),(663,'人次','rt'),(883,'出场率','rt')]
               if weekly else [(82,'名次','lt'),(180,'角色','lt'),(526,'人次','rt'),
                               (663,'出场率','rt'),(764,'升降','rt'),(883,'率差','rt')])
    for x,label,align in columns:
        text(x,heading_y,label,20 if label=='名次' else 22,accent if label in ('升降','率差') else c.muted,anchor=align,face='display')
    d.line((78,rule_y,887,rule_y),fill='#a08c60',width=2)
    height=(rows_bottom-rows_top)/len(roles)
    name_size=29 if len(roles)<=15 else 25
    number_size=34 if len(roles)<=15 else 29
    avatar_checks=[]
    for index,role in enumerate(roles):
        top=rows_top+index*height
        center=top+height*.5
        is_top=role['rank']<=3
        if is_top:
            d.rectangle((77,top+1,887,top+height-1),fill='#3b332b' if camp=='hunter' else '#203f3a')
        elif index%2:
            d.rectangle((77,top+1,887,top+height-1),fill='#142c32')
        if summary.get('template_version', 0)>=7:
            c.role_frame((78,top+1,887,top+height-1),camp,[role['hero_id']],compact=True,
                         ornament_slot=(403,top+3,435,top+height-3))
        rank_box=text(95,center,f"{role['rank']:02}",22 if camp=='hunter' else 20,
                      accent if is_top else c.muted,True,'mm')
        ah=min(48,int(height))
        aw=48
        ax,ay=120,int(center-ah/2)
        avatar_box=c.art(art[f"{camp}:{role['hero_id']}"]['icon'],(ax,ay,aw,ah),trim=True)
        avatar_height=avatar_box[3]-avatar_box[1]
        rank_height=rank_box[3]-rank_box[1]
        if avatar_height<=rank_height:
            raise ValueError('角色头像必须大于左侧名次数字')
        name_box=text(180,center,role['name'],name_size,c.ink,is_top,'lm',
                      max_width=218 if summary.get('template_version',0)>=7 else 248)
        rank_gap=avatar_box[0]-rank_box[2]
        name_gap=name_box[0]-avatar_box[2]
        previous_gap=avatar_box[1]-avatar_checks[-1]['avatar_box'][3] if avatar_checks else None
        if min(rank_gap,name_gap)<10 or (previous_gap is not None and previous_gap<0):
            raise ValueError('名次、头像或角色名间距不足')
        avatar_checks.append({'hero_id':role['hero_id'],'avatar_height':avatar_height,
                              'rank_digit_height':rank_height,'rank_box':rank_box,'avatar_box':avatar_box,
                              'name_box':name_box,'rank_avatar_gap':rank_gap,'avatar_name_gap':name_gap,
                              'previous_avatar_gap':previous_gap})
        text(663 if weekly else 526,center,f"{role['picks']:,}",25,c.muted,anchor='rm',max_width=130 if weekly else 83)
        text(883 if weekly else 663,center,role['pick_rate_percent']+'%',number_size,accent if is_top else c.ink,
             True,'rm',max_width=160 if weekly else 119)
        if not weekly:
            rank_delta,rate_delta,rank_color,rate_color=delta_text(role)
            text(764,center,rank_delta,24,rank_color,True,'rm',max_width=83)
            text(883,center,rate_delta,24,rate_color,True,'rm',max_width=102)
        if index<len(roles)-1:
            d.line((180,top+height,884,top+height),fill='#324b49',width=1)
    for x in ((520,690) if weekly else (438,539,675,775)):
        d.line((x,heading_y-2,x,rows_bottom),fill='#344b49',width=1)
    if not dense:
        note = '↑ 上升  ↓ 下降  — 不变   ·   率差单位：百分点'
        if weekly:
            note = ('本周采到的有效对局去重后，计入全部参赛者。' if summary.get('collection_scope') == 'collection_week'
                    else '历次完整采集按对局去重，统计全部参赛者。')
        text(180,1164,note,20 if weekly else 18,c.muted)
    c.footer(summary,2 if camp=='hunter' else 3,accent,header_page=dense)
    c.image.info['avatar_scale_checks']=avatar_checks
    c.image.info['metric_layout_checks']=metric_checks
    c.image.info['header_layout_checks']=header_checks
    return c.image


def render_cover(summary,font_path,bold_path,art):
    if summary.get('cover_layout')=='douyin_hero_v1':
        return render_cover_hero(summary,font_path,bold_path)
    if summary.get('cover_layout')=='unframed_character_collage_v1':
        return render_cover_collage(summary,font_path,bold_path,art)
    c=Canvas(font_path,bold_path)
    text,d=c.text,c.draw
    stamp=date.fromisoformat(summary['snapshot_date'])
    text(76,149,'逃出惊魂夜',44,'#e9dbc1',face='display')
    text(889,158,stamp.strftime('%Y.%m.%d'),28,'#88e4c4',True,'rt')
    c.tape((76,224,889,232))
    c.headline(73,282,'巅峰榜单',158)
    c.panel((76,467,885,544),outline='#a99b69')
    text(102,485,'2v8',47,'#8ce6c5',True,face='display')
    text(287,490,'巅峰战局数据日报' if summary.get('page_count', 4)>4 else '角色出场率日报',40,c.ink,face='display',max_width=505)
    c.gauge(846,505,27,'#9bedcd')
    text(80,576,'追捕榜',31,'#ffb778',face='display')
    text(890,582,'TOP 3',24,'#ffb778',True,'rt')
    for camp,y,color in [('hunter',635,'#ffb778'),('survivor',905,'#80e4c4')]:
        if camp=='survivor':
            text(80,847,'逃生榜',31,color,face='display')
            text(890,853,'TOP 3',24,color,True,'rt')
        for index,role in enumerate(summary['sides'][camp]['roles'][:3]):
            x=77+index*271
            card_height=166 if camp=='hunter' else 155
            c.panel((x,y,x+252,y+card_height),outline=color,fill=(15,34,40,230),
                    style='brass' if camp=='hunter' else 'wood')
            c.art(art[f"{camp}:{role['hero_id']}"]['icon'],(x+24,y+8,204,card_height-16))
            if summary.get('template_version', 0)>=7:
                c.role_frame((x,y,x+252,y+card_height),camp,[role['hero_id']])
    text(80,1096,f"{summary['match_count']:,} 场  ·  {summary['participant_picks']:,} 人次",34,c.ink,True)
    text(80,1146,'出场率  /  追捕搭档  /  逃生表现  /  榜前常用' if summary.get('page_count',4)>=8 else '出场率  /  名次升降  /  追捕搭档  /  逃生表现' if summary.get('page_count', 4)>4 else '追捕 × 逃生  /  名次升降  /  出场率变化',23,c.muted)
    c.footer(summary,1,'#80e4c4')
    return c.image


def render_cover_hero(summary,font_path,bold_path):
    c=Canvas(font_path,bold_path)
    manifest_path=ROOT/summary['cover_art']['manifest']
    payload=manifest_path.read_bytes()
    if hashlib.sha256(payload).hexdigest()!=summary['cover_art']['manifest_sha256']:
        raise ValueError('封面素材清单校验不一致')
    manifest=json.loads(payload)
    path=manifest_path.parent/manifest['file']
    if hashlib.sha256(path.read_bytes()).hexdigest()!=manifest['sha256']:
        raise ValueError('封面主视觉校验不一致')
    c.image=ImageOps.fit(Image.open(path).convert('RGB'),SIZE,method=Image.Resampling.LANCZOS)
    c.draw=ImageDraw.Draw(c.image)
    c.headline(76,177,'惊魂夜',94,'#c5d9d3')
    c.headline(71,288,'巅峰排行榜',130,'#fff0cd')
    c.text(80,454,summary['snapshot_date'].replace('-','.')+'  ·  '+summary['issue_label'],31,'#c2cfbf',True)
    c.image.info['critical_bounds']=c.content_bounds
    c.image.info['role_frame_checks']=[]
    c.image.info['cover_character_checks']=[{'camp':key.split(':')[0],'hero_id':int(key.split(':')[1])}
                                           for key in manifest['reference_keys']]
    return c.image


def render_cover_collage(summary,font_path,bold_path,art):
    c=Canvas(font_path,bold_path)
    c.headline(73,199,'惊魂夜巅峰排行榜',98,width=808)
    c.text(79,326,summary['snapshot_date'].replace('-','.'),32,'#a0e5d1',True)
    c.text(888,326,summary['issue_label'],32,'#e9dbc0',True,'rt',face='display')
    # Distribute both camps across the whole character field, preserving every
    # original portrait. One hunter followed by two survivors matches 12:22.
    hunters=list(summary['sides']['hunter']['roles'])
    survivors=list(summary['sides']['survivor']['roles'])
    ordered=[]
    while hunters or survivors:
        if hunters: ordered.append(('hunter',hunters.pop(0)))
        for _ in range(2):
            if survivors: ordered.append(('survivor',survivors.pop(0)))
    checks=[]
    for index,(camp,role) in enumerate(ordered):
        row,col=divmod(index,5)
        row_count=min(5,len(ordered)-row*5)
        x=round(82+(5-row_count)*163/2)+col*163+round(math.sin(index*2.4)*6)
        y=387+row*114+round(math.cos(index*1.7)*5)
        width=150+(index%3-1)*6
        height=125+(index%4-1)*3
        box=c.art(art[f"{camp}:{role['hero_id']}"]['icon'],(x,y,width,height),trim=True)
        checks.append({'camp':camp,'hero_id':role['hero_id'],'box':list(box)})
    c.image.info['critical_bounds']=c.content_bounds
    c.image.info['role_frame_checks']=[]
    c.image.info['cover_character_checks']=checks
    return c.image


def render_methodology(summary,font_path,bold_path):
    if summary.get('page_count') in (8,9):
        return render_methodology_eight(summary,font_path,bold_path)
    c=Canvas(font_path,bold_path)
    text=c.text
    text(76,145,'逃出惊魂夜 · 战局档案',27,'#80e4c4',face='display')
    text(889,145,summary['snapshot_date'].replace('-','.'),25,c.muted,True,'rt')
    c.headline(74,207,'榜单说明',75)
    comparison=summary.get('comparison',{}).get('label','暂无上期对比')
    cards=[('01','两榜前300 · 对局全员',f"{summary['public_players']}人公开，{summary['match_count']:,}场有效样本"),
           ('02','出场按人次计算','同局2名矿工，计2次出场'),
           ('03','巅峰2v8 · 完整10人','剔除含AI和标记未知的对局'),
           ('04',comparison,'↑ 名次上升   ↓ 名次下降   — 不变')]
    if summary.get('page_count', 4)>4:
        cards[1] = ('02', '角色出场 · 同场搭档', '角色按人次，追捕搭档每场计一组')
    for index,(number,title,line) in enumerate(cards):
        y=329+index*143
        c.panel((73,y,892,y+117),style=('paper','wood','hazard','ghost')[index])
        text(91,y+22,number,32,'#8de5c1',face='display')
        text(156,y+19,title,32,c.ink,True)
        text(156,y+70,line,27,c.muted,max_width=710)
    collected=datetime.fromisoformat(summary['collected_at'])
    first=datetime.fromisoformat(summary['battle_time_min'])
    last=datetime.fromisoformat(summary['battle_time_max'])
    text(79,950,'四项均值 = 指标合计 ÷ 有值出场人次' if summary.get('page_count', 4)>4 else '出场率 = 角色人次 ÷ 阵营总人次',29,'#8de5c1',True)
    text(79,999,f'采集：{collected:%Y.%m.%d %H:%M}（北京时间）',24,c.muted)
    text(79,1039,f'样本对局：{first:%Y.%m.%d} — {last:%Y.%m.%d}',24,c.muted)
    text(79,1096,'近期公开样本，不代表全服或采集日全天。',26,c.ink,True,max_width=807)
    text(79,1141,'率差 = 两期图示出场率之差，单位为百分点。',22,c.muted)
    c.footer(summary,summary.get('page_count', 4),'#80e4c4')
    return c.image


def render_methodology_eight(summary,font_path,bold_path):
    c=Canvas(font_path,bold_path)
    text=c.text
    text(76,145,'逃出惊魂夜 · 统计口径',27,'#80e4c4',face='display')
    text(889,145,summary['snapshot_date'].replace('-','.'),25,c.muted,True,'rt')
    c.headline(74,207,'榜单说明',75)
    text(80,286,'出场率 ≠ 常用角色票占比',30,'#8de5c1',True)
    sides=summary['sides']
    prefs=summary['player_preferences']
    c.panel((73,338,892,542),style='paper')
    text(94,357,'02—03页 · 角色出场率：看对局',31,c.ink,True)
    for y,line in zip((402,435,468,501),(
        '从两榜前300公开战绩找到对局，统计全员（含路人）。',
        '出场率 = 角色出场人次 ÷ 本阵营总人次。',
        '同局重复角色分别计；同一玩家多次出场会累计。',
        f"本期分母：追捕{sides['hunter']['sample_picks']:,}人次；逃生{sides['survivor']['sample_picks']:,}人次。")):
        text(96,y,line,25,c.muted,max_width=772)
    c.panel((73,557,892,826),style='ghost')
    text(94,578,('07—08页' if summary.get('page_count')==9 else '06—07页')+' · 常用角色：看玩家选择',31,c.ink,True)
    for y,line in zip((624,657,690,723,756,789),(
        '仅用该榜玩家本人、本阵营的有效战绩。',
        f"至少{prefs['minimum_matches']}场才参与；每人1票，投给使用最多的角色。",
        '最多次数并列时平分1票；未公开、样本不足不参与。',
        '票占比 = 角色分得票数 ÷ 有效参与人数。',
        f"本期分母：追捕{prefs['hunter']['eligible_players']}人；逃生{prefs['survivor']['eligible_players']}人。",
        f"未公开 / 不足：追捕{prefs['hunter']['private_players']} / {prefs['hunter']['insufficient_players']}人；逃生{prefs['survivor']['private_players']} / {prefs['survivor']['insufficient_players']}人。")):
        text(96,y,line,25,c.muted,max_width=772)
    pick_roles={r['hero_id']:r for r in sides['hunter']['roles']}
    vote_roles={r['hero_id']:r for r in prefs['hunter']['roles']
                if r['hero_id'] in pick_roles and r['exact_votes']['numerator']>0}
    example_id=5 if 5 in vote_roles else next(iter(vote_roles))
    pick,vote=pick_roles[example_id],vote_roles[example_id]
    name=pick['name'].split('（')[0]
    votes=vote['display_votes'].rstrip('0').rstrip('.')
    c.panel((73,841,892,971),style='wood')
    text(94,858,f'同一角色，两种占比 · {name}',28,c.ink,True)
    text(96,899,f"{pick['picks']:,}人次 ÷ {sides['hunter']['sample_picks']:,}人次 = {pick['pick_rate_percent']}% 出场率",25,c.muted,max_width=772)
    text(96,931,f"{votes}票（含分票）÷ {prefs['hunter']['eligible_players']}人 = {vote['vote_rate_percent']}% 常用票占比",25,'#8de5c1',True,max_width=772)
    collected=datetime.fromisoformat(summary['collected_at'])
    first=datetime.fromisoformat(summary['battle_time_min'])
    last=datetime.fromisoformat(summary['battle_time_max'])
    lines=[
        ('组合按场数占比；两阵营表现按有值人次取均值。' if summary.get('page_count')==9 else
         '组合按场数占比；四项表现按有值出场人次取均值。'),
        f'采集：{collected:%Y.%m.%d %H:%M}；对局：{first:%m.%d}—{last:%m.%d}。',
        f"{summary['match_count']:,}场近期公开样本，剔除AI、未知标记及不完整局。",
        '不代表全服、采集日全天或两榜各300人全员偏好。',
        '出场率与常用票占比不可直接相减或视为同一指标。',
        '升降按名次；率差为两期出场率之差，单位：百分点。',
    ]
    for index,line in enumerate(lines):
        text(79,981+index*33,line,24,c.ink if index==4 else c.muted,index==4,max_width=808)
    c.footer(summary,summary.get('page_count',8),'#80e4c4')
    return c.image


def douyin_preview(image,font_path,bold_path,guide=False):
    screen=Image.new('RGB',(1080,1920),'#081017')
    screen.paste(image,(0,240))
    overlay=Image.new('RGBA',screen.size)
    d=ImageDraw.Draw(overlay)
    d.rectangle((0,0,1080,202),fill=(0,0,0,205))
    d.rectangle((934,610,1080,1495),fill=(0,0,0,140))
    d.rectangle((0,1500,1080,1920),fill=(0,0,0,215))
    screen.paste(overlay,(0,0),overlay)
    d=ImageDraw.Draw(screen)
    font=lambda size,bold=False:ImageFont.truetype(str(bold_path if bold else font_path),size)
    d.text((60,90),'关注     推荐     图文',font=font(38,True),fill='white')
    d.text((62,1550),'@作者名称',font=font(32,True),fill='white')
    d.text((62,1610),'这里模拟发布文案、话题和音乐区域',font=font(28),fill='#d6dde2')
    d.text((62,1680),'抖音遮挡模拟 · 具体位置随版本和设备变化',font=font(26),fill='#a8b5bc')
    for index,label in enumerate(('头像','点赞','评论','收藏','分享')):
        y=640+index*163
        d.ellipse((974,y,1036,y+62),outline='white',width=3)
        d.text((1005,y+80),label,font=font(23),fill='white',anchor='mt')
    d.text((540,1835),'首页       朋友        ＋        消息        我',font=font(30),fill='white',anchor='mt')
    if guide:
        d.rectangle((SAFE_BOX[0],SAFE_BOX[1]+240,SAFE_BOX[2],SAFE_BOX[3]+240),outline='#7ef2bc',width=3)
        d.text((70,260),'绿框：标题、姓名、数据安全区域',font=font(27,True),fill='#7ef2bc')
    return screen
