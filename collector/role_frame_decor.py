"""Profession-specific frames using verified Image Gen decoration assets.

Use after panel() and portraits, before text; inset medallions occupy the
reserved bottom corners or border. Coordinates are the same (left, top, right, bottom) as panel().
"""
import hashlib
import io
import json
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageOps


# All 37 actual professions are covered, including the 34 currently pictured.
# Survivor ID 1 is an explicitly confirmed placeholder, not a character.
_ROLE_THEMES = {
    'hunter': {
        1: ('哑女', '#b6a2bc'), 2: ('怨灵小丑', '#d1a178'),
        3: ('疯象', '#aaa49a'), 4: ('魔警', '#91a6bc'),
        5: ('困兽', '#b58e67'), 6: ('冥蛇', '#9eb581'),
        7: ('丧心护士', '#c4a1a4'), 8: ('血衣教师', '#ba9b83'),
        9: ('影爪', '#b0a0c5'), 10: ('转校生', '#b5b18b'),
        11: ('画中女郎', '#b69cb6'), 12: ('少盟主', '#b0b99a'),
    },
    'survivor': {
        2: ('驯兽师', '#b3a27c'),
        3: ('舞女', '#c4a1b7'), 4: ('士兵', '#9eafa2'),
        5: ('矿工', '#b9a77e'), 6: ('医生', '#b3c3ba'),
        7: ('魔术师', '#b2a1c3'), 8: ('贵族', '#c2ad7d'),
        9: ('猎人', '#a4b491'), 10: ('爆破师', '#c1a078'),
        11: ('报童', '#b8af98'), 12: ('水鬼', '#8fbbb7'),
        13: ('管家', '#aeb7b4'), 14: ('科学家', '#a1bec1'),
        15: ('黑拳', '#bb9d88'), 16: ('船长', '#91bdc1'),
        17: ('灵媒', '#b2a3c5'), 18: ('主教', '#bdb496'),
        19: ('炼金师', '#aebd91'), 20: ('行刑官', '#adacb8'),
        21: ('吟游诗人', '#baa58c'), 22: ('学生会长', '#b1b697'),
        23: ('歌女', '#bcabc2'), 24: ('车夫', '#baa47c'),
        25: ('公子', '#b9a2b5'), 26: ('乞丐', '#afa58b'),
    },
}

_MOTIFS = {
    'hunter': ['缝线面具与破铃', '小丑帽与菱形铃铛', '象耳象鼻与獠牙', '警徽与锁链手铐',
               '兽夹与铁链', '盘蛇与分叉蛇信', '刻度针筒与卷纱绷带', '滴血课本与刻度戒尺',
               '黑猫眼耳、卷尾与切面珠宝', '兔子玩偶', '雕框肖像与画笔', '刀刃、长枪与烈焰'],
    'survivor': ['矿帽与矮人胡须', '驯兽鞭与火圈', '欧式羽毛蕾丝扇与舞绸', '军盾与刺刀', '矿镐与提灯',
                 '药箱与医疗十字', '高礼帽、纸牌与魔杖', '王冠与宝石花边', '猎枪', '捆束炸药与引线',
                 '相机与报纸', '鱼叉与海浪', '茶杯与钥匙', '原子轨道与粒子', '拳套与缠手带',
                 '双帆船、旗帜、罗盘与海浪', '水晶球与灵视之眼', '主教冠与圣十字', '炼金烧瓶与气泡',
                 '弯月长镰、缠握柄与垂链', '鲁特琴与琴弦', '学生徽章与签到夹板', '复古麦克风与音符',
                 '辐条车轮与车辕', '折扇与花枝', '乞讨碗与木杖'],
}
ROLE_THEMES = {
    f'{camp}:{hero}': {'name': name, 'motif': _MOTIFS[camp][hero-1], 'color': color}
    for camp, roles in _ROLE_THEMES.items() for hero, (name, color) in roles.items()
}


ASSET_DIR = Path(__file__).resolve().parent / 'data/role_frame_assets'


def role_frame_manifest():
    """Read the generated-art manifest without allowing a vector fallback."""
    path = ASSET_DIR / 'manifest.json'
    payload = path.read_bytes()
    manifest = json.loads(payload)
    if not isinstance(manifest.get('roles'), dict):
        raise ValueError('AI role-frame manifest has no role asset mapping')
    if set(ROLE_THEMES) != set(manifest['roles']):
        raise ValueError('AI role-frame assets do not cover all actual professions')
    return manifest, hashlib.sha256(payload).hexdigest()


def _emblem(camp, hero):
    manifest, _ = role_frame_manifest()
    key = f'{camp}:{hero}'
    entry = manifest['roles'][key]
    filename = entry['file']
    if not isinstance(filename, str) or Path(filename).name != filename or filename in ('.','..'):
        raise ValueError('Invalid AI role-frame asset filename: ' + key)
    payload = (ASSET_DIR / filename).read_bytes()
    if hashlib.sha256(payload).hexdigest() != entry['sha256']:
        raise ValueError('AI role-frame asset checksum differs: ' + key)
    with Image.open(io.BytesIO(payload)) as opened:
        image = opened.convert('RGBA')
    if not image.getchannel('A').getbbox():
        raise ValueError('AI role-frame asset is empty: ' + key)
    return image.crop(image.getchannel('A').getbbox())


def _fit_emblem(camp, hero, size):
    fitted=ImageOps.contain(_emblem(camp,hero),(size,size),Image.Resampling.LANCZOS)
    tile=Image.new('RGBA',(size,size))
    tile.alpha_composite(fitted,((size-fitted.width)//2,(size-fitted.height)//2))
    return tile


def decorate_role_frame(canvas, box, camp, hero_ids, compact=False, ornament_anchor='auto', ornament_slot=None):
    """Add profession engravings inside frame edges, returning checked regions.

    Etched rails preserve the inner rectangle inset by 18 px; compact rows
    preserve it at 7 px. Normal cards add complete painted prop clusters,
    straddling the bottom border. Their returned ornament_boxes reserve those
    small corner areas; all other content pixels remain untouched.
    Unknown IDs fail explicitly, so new professions cannot silently go generic.
    """
    heroes = [hero_ids] if isinstance(hero_ids, int) else list(hero_ids)
    if not heroes:
        return []
    if camp not in _ROLE_THEMES or any(h not in _ROLE_THEMES[camp] for h in heroes):
        raise ValueError('Missing profession-specific frame engraving')
    x0, y0, x1, y1 = map(int, box)
    w, h = x1-x0, y1-y0
    if min(w,h) < 10:
        raise ValueError('Role frame is too small')
    layer = Image.new('RGBA',(w,h))
    d = ImageDraw.Draw(layer)
    inset = min(7 if compact else 18, max(2, (min(w,h)-2)//3))
    for index, hero in enumerate(heroes):
        _, color = _ROLE_THEMES[camp][hero]
        rgb = tuple(bytes.fromhex(color.lstrip('#')))
        alpha = 32 if compact else 105
        # Segmented profession-colored rails, with pearl/chain details.
        yy = 2 + index*2
        d.line((10,yy,w-11,yy), fill=rgb+(alpha,), width=1)
        d.line((10,h-yy-1,w-11,h-yy-1), fill=rgb+(alpha,), width=1)
        for xx in range(22+index*9,w-18,35 if compact else 25):
            d.ellipse((xx,h-5,xx+2,h-3),fill=rgb+(alpha,))
        # Larger corner sketches retain their outer detail, while a strict mask
        # below keeps every pixel away from the central text/portrait area.
        size = min(26 if compact else 49, h-4)
        glyph = _fit_emblem(camp,hero,size)
        strength = .15 if compact else .67
        glyph.putalpha(glyph.getchannel('A').point(lambda value: int(value*strength)))
        positions = [(2,2),(w-size-2,h-size-2)] if index % 2 == 0 else [(w-size-2,2),(2,h-size-2)]
        for left,top in positions:
            layer.alpha_composite(glyph,(left,top))
        if not compact:
            # Tiny complete medallions on both side rails show the full symbol.
            tiny = _fit_emblem(camp,hero,16)
            tiny.putalpha(tiny.getchannel('A').point(lambda value: int(value*.65)))
            cy = min(h-18,max(2,int(h*(index+1)/(len(heroes)+1))-8))
            layer.alpha_composite(tiny,(1,cy)); layer.alpha_composite(tiny,(w-17,cy))
        # The four signature professions also alter the edge geometry.
        if (camp,hero)==('survivor',16):
            for yy in (h-8,h-13):
                for xx in range(18,w-32,30):
                    d.arc((xx,yy-5,xx+30,yy+5),5,175,fill=rgb+(alpha,),width=1)
        elif (camp,hero)==('survivor',20):
            for xx in range(34,w-35,41):
                d.arc((xx,3,xx+24,14),190,350,fill=rgb+(alpha,),width=1)
        elif (camp,hero)==('hunter',7):
            for xx in range(26,w-25,35):
                d.line((xx,3,xx+8,10),fill=rgb+(alpha,),width=1)
                d.line((xx+4,3,xx+12,10),fill=rgb+(alpha,),width=1)
        elif (camp,hero)==('hunter',9):
            for xx in range(30,w-24,47):
                d.polygon(((xx,3),(xx+5,8),(xx,13),(xx-5,8)),outline=rgb+(alpha,))
    mask=Image.new('L',(w,h),255)
    ImageDraw.Draw(mask).rectangle((inset,inset,w-inset-1,h-inset-1),fill=0)
    layer.putalpha(ImageChops.multiply(layer.getchannel('A'),mask))
    canvas.image.paste(layer,(x0,y0),layer)
    ornament_boxes=[]
    if compact and ornament_slot is not None:
        sx0,sy0,sx1,sy1=map(int,ornament_slot)
        glyph=ImageOps.contain(_emblem(camp,heroes[0]),(sx1-sx0,sy1-sy0),Image.Resampling.LANCZOS)
        left,top=sx0+(sx1-sx0-glyph.width)//2,sy0+(sy1-sy0-glyph.height)//2
        canvas.image.paste(glyph,(left,top),glyph)
        ornament_boxes.append([left,top,left+glyph.width,top+glyph.height])
    if not compact:
        if ornament_anchor not in ('auto','bottomcenter','bottomright','bottomleft'):
            raise ValueError('Unknown role ornament anchor')
        for index,hero in enumerate(heroes):
            if len(heroes)>1:
                anchor='bottomleft' if index%2==0 else 'bottomright'
            else:
                anchor=('bottomcenter' if h<=180 else 'bottomright') if ornament_anchor=='auto' else ornament_anchor
            size=88 if h<=180 or len(heroes)>1 else 96
            if len(heroes)>1:
                cx=x0-24 if index%2==0 else x1+30
                cy=y1-26
            else:
                cx=x1-16
                cy=y1-12 if h<=180 else y1-10
            glyph=_fit_emblem(camp,hero,size)
            left,top=int(cx-size/2),int(cy-size/2)
            canvas.image.paste(glyph,(left,top),glyph)
            ornament_boxes.append([left,top,left+size,top+size])
    checks=canvas.image.info.setdefault('role_frame_decor_checks',[])
    item={'box':[x0,y0,x1,y1],'camp':camp,'hero_ids':heroes,'compact':compact,
          'protected_core':[x0+inset,y0+inset,x1-inset,y1-inset],
          'ornament_boxes':ornament_boxes,
          'themes':[_ROLE_THEMES[camp][hero][0] for hero in heroes]}
    checks.append(item)
    return item
