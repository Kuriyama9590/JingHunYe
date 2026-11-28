"""Portrait motion graphics for the November 14 issue of the local weekly report."""

import io
import json
import math
import re
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps


ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / 'collector/data'
SOURCE = ROOT / 'outputs/周报成品/第01期_2026-11-14'
WIDTH, HEIGHT = 1080, 1920
PAPER, MUTED, FAINT = '#f7f3e5', '#c1d1ce', '#8aabae'
GOLD, MINT, ORANGE, LILAC = '#f0c780', '#84e6cc', '#ffb18f', '#d4bbf6'
INK, RULE = '#101d25', '#41565c'
ACCENTS = (GOLD, GOLD, MINT, MINT, ORANGE, GOLD, MINT)
SECTIONS = ('封面', '样本', '逃生', '榜前', '追捕', '搭档', '原刊')
CN_FONT = ART / 'poster_fonts/NotoSansSC-VF.ttf'
LATIN_FONT = Path('C:/Windows/Fonts/bahnschrift.ttf')
MONO_FONT = Path('C:/Windows/Fonts/consola.ttf')


def rgb(hexcolor):
    return tuple(bytes.fromhex(hexcolor.lstrip('#')))


def mix(first, second, amount):
    return tuple(round(left + (right - left) * amount) for left, right in zip(rgb(first), rgb(second)))


def unit(value):
    return min(1, max(0, value))


def ease(value):
    return 1 - (1 - unit(value)) ** 3


def enter(clock, delay=0, length=.62):
    return ease((clock - delay) / length)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def role(row):
    match = re.fullmatch(r'([^（]+)（([^）]+)）', row['name'])
    return match.groups() if match else (row['name'], row['name'])


@lru_cache(maxsize=4)
def font_bytes(path):
    return path.read_bytes()


@lru_cache(maxsize=128)
def face(size, weight, style):
    path = {'cn': CN_FONT, 'num': LATIN_FONT, 'mono': MONO_FONT}[style]
    if not path.exists():
        path = CN_FONT
    font = ImageFont.truetype(io.BytesIO(font_bytes(path)), size)
    if path == CN_FONT:
        font.set_variation_by_axes([weight])
    elif path == LATIN_FONT:
        font.set_variation_by_axes([min(weight, 700), 89])
    return font


@lru_cache(maxsize=650)
def lettering(content, size, color, weight, style):
    font = face(size, weight, style)
    left, top, right, bottom = font.getbbox(content, anchor='lt')
    result = Image.new('RGBA', (max(1, right - left + 2), max(1, bottom - top + 2)))
    ImageDraw.Draw(result).text((1 - left, 1 - top), content, font=font, fill=color, anchor='lt')
    return result


def paste(image, asset, left, top, opacity=1):
    if opacity <= 0:
        return
    mask = asset.getchannel('A')
    if opacity < .998:
        mask = mask.point([round(value * opacity) for value in range(256)])
    image.paste(asset, (round(left), round(top)), mask)


def text(image, left, top, content, size, color=PAPER, weight=600, style='cn', align='left', anim=1):
    asset = lettering(str(content), size, color, weight, style)
    shift = asset.width / 2 if align == 'center' else asset.width if align == 'right' else 0
    paste(image, asset, left - shift, top + 19 * (1 - anim), anim)
    return asset.width


def line(image, left, top, right, bottom, color=RULE, width=2):
    ImageDraw.Draw(image).line((round(left), round(top), round(right), round(bottom)), fill=color, width=width)


def diamond(image, center_x, center_y, radius, fill, outline=None):
    ImageDraw.Draw(image).polygon([(round(center_x), round(center_y - radius)), (round(center_x + radius), round(center_y)),
                                  (round(center_x), round(center_y + radius)), (round(center_x - radius), round(center_y))], fill, outline)


def numeral(image, left, top, value, size, suffix='%', color=PAPER, anim=1):
    width = text(image, left, top, value, size, color, 650, 'num', anim=anim)
    is_percent = suffix == '%'
    text(image, left + width + 7, top + size * (.35 if is_percent else .42), suffix,
         round(size * (.43 if is_percent else .32)), color, 600, 'num' if is_percent else 'cn', anim=anim)


def dial(image, center_x, center_y, radius, accent, portion=None, clock=0):
    draw = ImageDraw.Draw(image)
    for extra, stroke in [(0, 2), (-12, 1)]:
        reach = radius + extra
        draw.ellipse((center_x-reach, center_y-reach, center_x+reach, center_y+reach), outline=mix(INK,accent,.35), width=stroke)
    for step in range(48):
        angle = math.tau * step / 48
        outer = radius + (12 if step % 4 == 0 else 7)
        draw.line((center_x + (radius+3) * math.cos(angle), center_y + (radius+3) * math.sin(angle),
                   center_x + outer * math.cos(angle), center_y + outer * math.sin(angle)), fill=mix(INK,accent,.53), width=2)
    if portion is not None and portion > 0:
        box = (center_x-radius, center_y-radius, center_x+radius, center_y+radius)
        draw.arc(box, -90, -90 + 360 * portion, fill=accent, width=7)
        angle = math.radians(-90 + 360 * portion)
        diamond(image, center_x + (radius-3) * math.cos(angle), center_y + (radius-3)*math.sin(angle), 7, accent)
    elif portion is None:
        angle = -65 + clock * 5
        draw.arc((center_x-radius,center_y-radius,center_x+radius,center_y+radius), angle, angle+34, fill=accent, width=4)


def chapter(image, clock, index, eyebrow, title, detail):
    accent = ACCENTS[index]
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((79,258,142,299), radius=3, fill=accent)
    text(image, 111, 266, f'{index:02d}', 26, INK, 650, 'num', 'center')
    text(image, 162, 267, eyebrow, 27, accent, 500, 'mono')
    text(image, 75, 343, title, 87, PAPER, 860, anim=enter(clock, -.12, .52))
    text(image, 81, 465, detail, 32, MUTED, 510, anim=enter(clock, .02, .55))


def base_background(index):
    accent = ACCENTS[index]
    small_w, small_h = 360, 640
    grid_y, grid_x = np.mgrid[0:small_h, 0:small_w] / np.array([small_h,small_w])[:,None,None]
    where = (.72,.34) if index in (1,4,5) else (.25,.4)
    light = np.exp(-(((grid_x-where[0])/.65)**2+((grid_y-where[1])/.32)**2)*1.3)
    tint = np.array(rgb(accent),dtype='f')
    cool = np.exp(-(((grid_x-.50)/.9)**2+((grid_y-.63)/.48)**2))
    values = np.array([8,17,25]) + light[:,:,None] * (tint*.077+np.array([3,4,5])) + cool[:,:,None]*[2,9,11]
    field = Image.fromarray(values.astype('uint8')).resize((WIDTH,HEIGHT), Image.Resampling.BICUBIC)
    with Image.open(ART/'poster_decor/night_border_v1.png') as scene:
        decor = ImageOps.fit(scene.convert('RGB'),(WIDTH,HEIGHT),centering=(.5,.55))
    field = Image.blend(field,decor,.16 if index != 6 else .21)
    grain = np.random.default_rng(4611).normal(0,.98,(HEIGHT,WIDTH)).astype(np.int16)
    field = Image.fromarray(np.clip(np.asarray(field).astype(np.int16)+grain[:,:,None],0,255).astype('uint8'))
    draw = ImageDraw.Draw(field,'RGBA')
    for offset in (0,27,55):
        draw.ellipse((735+offset,205+offset,1479-offset,949-offset),outline=(*rgb(accent),18),width=1)
    for ycoord in range(562,1394,38):
        draw.line((1010,ycoord,1018 if ycoord%76 else 1026,ycoord),fill=(*rgb(accent),47),width=2)
    return field


class Edition:
    def __init__(self,timeline):
        self.beats = {index:cues[1][0] for index,(_,_,cues) in enumerate(timeline) if len(cues)>1}
        self.data = read_json(SOURCE/'图片数据与口径.json')
        audit = read_json(SOURCE/'数据独立复核.json')
        if not audit['passed'] or self.data['run_id'] != audit['run_id']:
            raise ValueError('周报与复核记录不匹配')
        self.date = date.fromisoformat(self.data['snapshot_date'])
        self.sides = self.data['sides']
        self.board = self.data['board_usage']['survivor']
        self.pair = self.data['supplemental_statistics']['hunter_pairs']['top_three'][0]
        self.avatars = read_json(ART/'poster_assets/avatars.json')['roles']
        self.backs = {index: base_background(index) for index in range(1,7)}
        self.cover = self.cover_plate()
        self.cards = [self.poster(number,width,angle) for number,width,angle in ((4,350,10),(5,350,-10),(1,412,0))]

    def cover_plate(self):
        wide, tall = WIDTH+64, HEIGHT+80
        with Image.open(ROOT/self.data['cover_art']['artwork_file']) as original:
            original = original.convert('RGB')
            art = original.resize((wide, round(wide*original.height/original.width)), Image.Resampling.LANCZOS)
        plate = Image.new('RGB',(wide,tall),'#0c1929')
        top = 196
        ramp = np.minimum(np.clip(np.arange(art.height)/155,0,1),np.clip((art.height-np.arange(art.height))/165,0,1))
        mask = Image.fromarray((ramp*255).astype('uint8')[:,None]).resize(art.size)
        plate.paste(art,(0,top),mask)
        coord = np.arange(tall)
        darkness = (.15 * np.exp(-((coord-470)/265)**2) + .65*np.clip((coord-1260)/480,0,1))
        shade = Image.fromarray((darkness*255).astype('uint8')[:,None]).resize(plate.size)
        plate.paste('#08131d',(0,0,wide,tall),shade)
        return plate

    @lru_cache(maxsize=28)
    def avatar(self, side, hero_id, target):
        name = self.avatars[f'{side}:{hero_id}']['icon']
        with Image.open(ART/'poster_assets'/name) as source:
            image = source.convert('RGBA')
        image = image.crop(image.getchannel('A').getbbox())
        image = ImageOps.contain(image,(target,target),Image.Resampling.LANCZOS)
        result = Image.new('RGBA',(target+42,target+46))
        left, top = (result.width-image.width)//2, (result.height-image.height)//2-3
        shadow = Image.new('RGBA',result.size)
        shadow.paste((0,4,9,175),(left,top+9,left+image.width,top+9+image.height),image.getchannel('A'))
        result.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(8)))
        result.alpha_composite(image,(left,top))
        return result

    @staticmethod
    def poster(number,width,angle):
        with Image.open(next((SOURCE / '逐页图片').glob(f'{number:02d}_*.png'))) as raw:
            art = raw.convert('RGB').resize((width,round(width*4/3)),Image.Resampling.LANCZOS)
        art = ImageOps.expand(art,border=3,fill='#c5bda0').convert('RGBA')
        stage = Image.new('RGBA',(art.width+70,art.height+80))
        shadow = Image.new('RGBA',stage.size)
        ImageDraw.Draw(shadow).rectangle((35,42,35+art.width,42+art.height), fill=(1,9,16,205))
        stage.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(15)))
        stage.alpha_composite(art,(32,28))
        return stage.rotate(angle,Image.Resampling.BICUBIC,expand=True)

    def opening(self, clock):
        phase = unit(clock/4.3)
        left, top = round(25+24*phase), round(12+40*phase)
        image = self.cover.crop((left,top,left+WIDTH,top+HEIGHT))
        draw = ImageDraw.Draw(image,'RGBA')
        for index in range(16):
            offset = (index*193.31+clock*(5+index%6)) % 1000
            level = 690+(index*127.47-clock*(6+index%5))%774
            radius = 1+index%3
            draw.ellipse((offset-radius,level-radius,offset+radius,level+radius),fill=(245,204,136,round(42+45*(.5+.5*math.sin(index+clock)))))
        diamond(image,89,285,10,GOLD)
        text(image,114,269, f'WEEK {self.date.isocalendar().week:02d}   /   VIDEO EDITION',31,GOLD,550,'mono')
        text(image,76,349,'逃出惊魂夜',68,PAPER,720)
        text(image,69,453,'巅峰周报',152,PAPER,900,anim=.87+.13*enter(clock,0,.45))
        line(image,83,638,84+157*enter(clock,-.10,.7),638,GOLD,5)
        text(image,82,677,'巅峰 2v8   /   角色出场观察',34,MUTED,550)
        line(image,82,1467,126,1467,GOLD,3)
        text(image,141,1453,'本期看点',26,GOLD,600)
        text(image,81,1522,'矿工和行刑官，谁才是逃生第一？',51,PAPER,750,anim=.82+.18*enter(clock,.06,.6))
        return image

    def scope(self, image, clock):
        data = self.data
        chapter(image,clock,1,'FIELD SAMPLE','这次，数了多少场？','巅峰 2v8  /  四批公开战绩合并统计')
        text(image,82,605,'跨批去重后的有效对局',37,GOLD,600,anim=enter(clock,.05))
        counted = round(data['match_count'] * enter(clock,.1,self.beats[1]-.24))
        numeral(image,71,688,f'{counted:,}',202,'场',anim=enter(clock,-.05,.42))
        first,last = (data[key][5:10].replace('-','.') for key in ('battle_time_min','battle_time_max'))
        text(image,83,904,f'实际对局日期    {first}  —  {last}',35,MUTED,510,anim=enter(clock,.22))
        line(image,82,1000,925,1000)
        text(image,82,1039,'采集批次',30,FAINT,600)
        positions = [289,487,685,885]
        line(image,positions[0],1056,positions[-1],1056,RULE,3)
        line(image,positions[0],1056,positions[0]+(positions[-1]-positions[0])*enter(clock,.42,1.24),1056,GOLD,3)
        for index, source in enumerate(data['source_provenance']):
            position = positions[index]; progress = enter(clock,.38+.16*index,.4)
            diamond(image,position,1056,round(8*progress),GOLD)
            stamp = source['run_id'][:8]
            text(image,position,1092,stamp[4:6]+'.'+stamp[6:8],28,MUTED,510,'mono','center',progress)
        line(image,82,1189,925,1189)
        line(image,504,1236,504,1378)
        for side,label,accent,left in [('hunter','追捕出场人次',ORANGE,82),('survivor','逃生出场人次',MINT,550)]:
            text(image,left,1231,label,32,accent,600,anim=enter(clock,.46))
            text(image,left-2,1292,f'{data["sides"][side]["sample_picks"]:,}',74,PAPER,620,'num',anim=enter(clock,.53))

    def ranks(self,image,clock,side):
        hunter = side == 'hunter'
        index = 4 if hunter else 2
        color = ACCENTS[index]
        group = self.sides[side]
        title = '追捕方，礼温领跑' if hunter else '全员逃生出场榜'
        camp = '追捕' if hunter else '逃生'
        chapter(image,clock,index,'HUNTER PICKS' if hunter else 'SURVIVOR PICKS',title,
                f'统计样本内全部{camp}席位  /  {group["sample_picks"]:,} 人次')
        leader, runner, third = group['roles'][:3]
        name, job = role(leader)
        center, label = (748,83) if hunter else (277,515)
        dial(image,center,791,169,color,float(leader['pick_rate_percent'])/100 * enter(clock,.14,1.05))
        portrait = self.avatar(side,leader['hero_id'],291 if hunter else 270)
        drift = 5*math.sin(clock*1.15)
        motion = enter(clock,.09,.75)
        paste(image,portrait,center-portrait.width/2+(1-motion)*(-30 if not hunter else 30),791-portrait.height/2+drift,motion)
        text(image,label,599,'NO.01',33,color,650,'num',anim=enter(clock,-.04))
        text(image,label,659,name if hunter else job,86,PAPER,820,anim=enter(clock,.03))
        text(image,label+2,769,job if hunter else name,36,MUTED,550,anim=enter(clock,.10))
        numeral(image,label-3,843,leader['pick_rate_percent'],103,'%',color,enter(clock,.16))
        text(image,82,1030,'紧随其后',30,FAINT,570)
        line(image,233,1050,923,1050)
        if not hunter:
            note = enter(clock,self.beats[2]-.22,.52)
            if note:
                brush = ImageDraw.Draw(image)
                left = round(924-218*note)
                brush.rounded_rectangle((left,1024,926,1074),radius=4,fill=INK,outline=mix(INK,MINT,note*.65),width=2)
                if note > .65:
                    text(image,817,1034,f'仅差 {runner["picks"]-third["picks"]} 次',28,MINT,650,'cn','center',note)
        for order, row in enumerate((runner,third)):
            top = 1107+order*155
            progress = enter(clock,.29+order*.16,.68)
            text(image,81,top+15,f'{row["rank"]:02d}',52,color,650,'num',anim=progress)
            small = self.avatar(side,row['hero_id'],81)
            paste(image,small,156,top-22,progress)
            row_name,row_job = role(row)
            text(image,287,top+1,row_name if hunter else row_job,44,PAPER,700,anim=progress)
            text(image,289,top+62,f'{row["picks"]:,} 次出场',28,MUTED,500,anim=progress)
            text(image,923,top+5,row['pick_rate_percent']+'%',57,PAPER,600,'num','right',progress)
            line(image,593,top+85,922,top+85,RULE,3)
            line(image,593,top+85,593+329*float(row['pick_rate_percent'])/100*progress,top+85,color,6)

    def comparison(self,image,clock):
        chapter(image,clock,3,'TWO SAMPLES','换个样本，榜首换人','历次逃生榜前 300 名  /  只计各批玩家本人的有效记录')
        groups = (self.sides['survivor'],self.board)
        for column,(left,label,group) in enumerate(zip((83,638),('全员出场率','榜前使用占比'),groups)):
            line(image,left,604,left+256,604,MINT if column else FAINT,3)
            text(image,left,640,label,45,PAPER,700,anim=enter(clock,.04+column*.12))
            text(image,left,715,f'{group["sample_picks"]:,} 人次',31,MUTED,500,anim=enter(clock,.12+column*.12))
        ranks_y = {1:885,3:1064,5:1243}
        line(image,375,863,375,1267,RULE,1)
        line(image,590,863,590,1267,RULE,1)
        for hero_id,accent in [(5,MINT),(20,GOLD)]:
            rows = [next(row for row in group['roles'] if row['hero_id']==hero_id) for group in groups]
            start, end = (ranks_y[row['rank']] for row in rows)
            delay = self.beats[3] - (2.48 if hero_id==5 else 2.06)
            progress = enter(clock,delay,1.53)
            mark = np.linspace(0,progress,max(2,round(52*progress)))
            points = [(round(375+215*value),round(start+(end-start)*value*value*(3-2*value))) for value in mark]
            brush = ImageDraw.Draw(image)
            brush.line(points,fill=INK,width=13)
            brush.line(points,fill=accent,width=5,joint='curve')
            diamond(image,375,start,8,accent)
            diamond(image,*points[-1],8,accent)
            for column,(left,row,mid) in enumerate(zip((84,634),rows,(start,end))):
                _, job = role(row)
                reveal = enter(clock,.11 if not column else delay+.82,.68)
                text(image,left,mid-35,job,47,PAPER,740,anim=reveal)
                width = lettering(job,47,PAPER,740,'cn').width
                text(image,left+width+15,mid-20,f'#{row["rank"]:02d}',29,accent,650,'num',anim=reveal)
                value = row['usage_rate_percent' if column else 'pick_rate_percent']
                text(image,left+2,mid+30,value+'%',40,accent,570,'num',anim=reveal)
        line(image,82,1377,923,1377)
        text(image,82,1411,'左右是两组样本，不是前后两周的排名变化。',31,MUTED,520,anim=enter(clock,self.beats[3]-.25))

    def partners(self,image,clock):
        chapter(image,clock,5,'DUO FREQUENCY','这两位最常同场','追捕搭档按场次排名  /  每场只记一组')
        lookup = {row['hero_id']:row for row in self.sides['hunter']['roles']}
        for order,hero_id in enumerate(self.pair['hero_ids']):
            center = 277 if order==0 else 715
            accent = ORANGE if order==0 else LILAC
            motion = enter(clock,.04+.14*order,.78)
            dial(image,center,757,151,accent,clock=clock)
            avatar = self.avatar('hunter',hero_id,260)
            drift = 4*math.sin(clock*1.15+order)
            paste(image,avatar,center-avatar.width/2+(1-motion)*(-87 if order==0 else 87),757-avatar.height/2+drift,motion)
            name,job = role(lookup[hero_id])
            text(image,center,960,name,59,PAPER,780,'cn','center',motion)
            text(image,center,1040,job,32,accent,550,'cn','center',motion)
        diamond(image,496,757,41,INK,mix(INK,GOLD,.7))
        motion = enter(clock,.32,.48)
        half = round(13*motion)
        line(image,496-half,757-half,496+half,757+half,GOLD,4)
        line(image,496+half,757-half,496-half,757+half,GOLD,4)
        line(image,82,1141,923,1141)
        text(image,82,1182,'同场占比',33,GOLD,600,anim=enter(clock,.34))
        reveal = enter(clock,self.beats[5]-.45,.63)
        numeral(image,76,1246,self.pair['match_rate_percent'],127,'%',PAPER,reveal)
        text(image,599,1204,f'{self.pair["matches"]:,} 场同场',47,PAPER,690,anim=reveal)
        text(image,601,1287,f'样本共 {self.data["match_count"]:,} 场',32,MUTED,500,anim=reveal)
        brush = ImageDraw.Draw(image)
        fill = 843 * float(self.pair['match_rate_percent'])/100*enter(clock,self.beats[5]-.45,1.2)
        brush.rectangle((82,1409,925,1420),fill=RULE)
        if fill >= 1:
            brush.rectangle((82,1409,82+round(fill),1420),fill=GOLD)
        for tick in (1,2,3):
            left = round(82+843*tick/4)
            brush.rectangle((left-3,1407,left+3,1422),fill=INK)

    def archive(self,image,clock):
        chapter(image,clock,6,'PRINT ARCHIVE','你的角色排第几？','本期十图：角色出场、追捕组合与榜前玩家表现')
        progress = enter(clock,.08,1.0)
        for index,(asset,offset) in enumerate(zip(self.cards,(-198,198,0))):
            center = 510 + offset * progress
            center_y = (991 if index<2 else 963)+4*math.sin(clock+index)+(1-progress)*32
            paste(image,asset,center-asset.width/2,center_y-asset.height/2,enter(clock,.06+.07*index,.52))
        line(image,82,1351,925,1351)
        text(image,82,1393,'图文原刊',31,MINT,600)
        text(image,923,1388,self.date.strftime('%Y.%m.%d')+'   /   10 PAGES',30,MUTED,500,'mono','right')

    def scene(self,index,clock):
        if index==0:
            return self.opening(clock)
        image = self.backs[index].copy()
        if index == 1:
            self.scope(image,clock)
        elif index in (2,4):
            self.ranks(image,clock,'hunter' if index==4 else 'survivor')
        elif index == 3:
            self.comparison(image,clock)
        elif index == 5:
            self.partners(image,clock)
        else:
            self.archive(image,clock)
        return image

    def chrome(self,image,index,clock,span):
        accent = ACCENTS[index]
        brush = ImageDraw.Draw(image)
        brush.arc((82,119,126,163),202,500,fill=accent,width=3)
        for offset in (0,9):
            line(image,91+offset,151,105+offset,130,accent,4)
        text(image,150,121,'惊魂夜数据站',34,PAPER,680)
        text(image,949,127,self.date.strftime('%Y.%m.%d'),31,MUTED,500,'mono','right')
        diamond(image,977,141,5,accent)
        line(image,82,193,984,193,mix(INK,'#c5d2c8',.42),1)
        line(image,82,193,145,193,accent,3)
        for step in range(7):
            left = 82+step*130
            line(image,left,1725,left+116,1725,mix(INK,'#a8c1c0',.34),3)
            part = 1 if step < index else unit(clock/span) if step==index else 0
            if part:
                line(image,left,1725,left+116*part,1725,accent,4)
        text(image,81,1760,'NIGHT INDEX   /   WEEKLY',25,FAINT,500,'mono')
        text(image,825,1754,SECTIONS[index],28,MUTED,600,'cn','right')
        text(image,976,1759,f'{index+1:02d} / 07',27,accent,600,'mono','right')

    def caption(self,image,index,clock,cues):
        if index==0:
            return
        for begin,end,caption in cues:
            if not begin <= clock <= end:
                continue
            size = 37
            words = [caption]
            if lettering(caption,size,PAPER,620,'cn').width>783:
                breaks = [idx+1 for idx,char in enumerate(caption[:-1]) if char in '，。？；：']
                middle = min(breaks or range(1,len(caption)),key=lambda idx:abs(idx-len(caption)/2))
                words = [caption[:middle],caption[middle:]]
            top = 1536 if len(words)==2 else 1561
            line(image,83,1533,83,1618,ACCENTS[index],4)
            for offset,phrase in enumerate(words):
                text(image,110,top+offset*52,phrase,size,PAPER,620)
            break


def wipe(previous,current,progress,accent):
    amount = unit(progress)
    sweep = (-.19+1.39*(amount*amount*(3-2*amount)))*WIDTH
    corners = [(0,0),(round(sweep+92),0),(round(sweep-92),HEIGHT),(0,HEIGHT)]
    mask=Image.new('L',(WIDTH,HEIGHT))
    ImageDraw.Draw(mask).polygon(corners,fill=255)
    result = Image.composite(current,previous,mask)
    line(result,sweep+92,0,sweep-92,HEIGHT,accent,3)
    return result
