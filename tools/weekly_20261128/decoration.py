"""Compositing helpers for generated map and role ornamentation."""

from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from style import ROOT


ATLAS = ROOT / '素材/周报徽标/2026-11-28/周报徽标原图.png'
CORNER_ATLAS = ATLAS.with_name('周报框角原图.png')
EMBLEM_CELLS = {
    '惊魂马戏团': (0, 0), '惊魂火车站': (1, 0), '惊魂码头': (2, 0),
    '惊魂不夜楼': (0, 1), 'hunter': (1, 1), 'survivor': (2, 1),
}
METAL_TONES = {
    '惊魂马戏团': ((88, 34, 24), (249, 173, 92)),
    '惊魂火车站': ((35, 54, 65), (165, 195, 211)),
    '惊魂码头': ((22, 66, 64), (124, 207, 196)),
    '惊魂不夜楼': ((74, 33, 33), (238, 150, 94)),
    'hunter': ((78, 42, 33), (235, 176, 108)),
    'survivor': ((32, 62, 68), (174, 219, 200)),
}


@lru_cache(maxsize=2)
def _atlas(path=ATLAS):
    with Image.open(path) as file:
        image = file.convert('RGBA')
    if path == CORNER_ATLAS:
        # The generated corner sheet includes a soft translucent studio matte.
        # Its solid engravings are nearly opaque, so retain those with a soft alpha ramp.
        matte = image.getchannel('A').point(lambda value: max(0, min(255, round((value - 192) * 255 / 50))))
        image.putalpha(matte)
    if (image.width % 3 or image.height % 2 or
            image.getchannel('A').getextrema()[0] != 0):
        raise ValueError(f'{path.name}须为带透明通道的三列两行图集')
    return image


def _tile(atlas, name):
    column, row = EMBLEM_CELLS[name]
    width, height = atlas.width // 3, atlas.height // 2
    crop = atlas.crop((column * width, row * height, (column + 1) * width, (row + 1) * height))
    bounds = crop.getchannel('A').point(lambda value: 255 if value >= 60 else 0).getbbox()
    if not bounds:
        raise ValueError(f'生成徽标没有可用内容 {name}')
    left, top, right, bottom = bounds
    return crop.crop((max(0, left - 13), max(0, top - 13),
                      min(width, right + 13), min(height, bottom + 13)))


@lru_cache(maxsize=48)
def _emblem(name, size):
    crop = _tile(_atlas(), name)
    tile = ImageOps.contain(crop, (size, size), Image.Resampling.LANCZOS)
    result = Image.new('RGBA', (size, size))
    result.alpha_composite(tile, ((size - tile.width) // 2, (size - tile.height) // 2))
    return result


def add_emblem(layer, name, x, y, size):
    layer.alpha_composite(_emblem(name, size), (x, y))


def add_page_mark(layer, color, map_name=None, camp=None):
    if map_name:
        add_portrait_halo(layer, 803, 92, 205, color)
        add_emblem(layer, map_name, 815, 97, 184)
    elif camp:
        add_portrait_halo(layer, 801, 92, 205, color)
        add_emblem(layer, camp, 818, 101, 177)
    else:
        add_portrait_halo(layer, 815, 100, 190, color)
        add_emblem(layer, 'hunter', 818, 113, 104)
        add_emblem(layer, 'survivor', 900, 163, 106)


def _mixed(first, second, weight):
    return tuple(round((1 - weight) * first[i] + weight * second[i]) for i in range(3))


def _beveled_path(left, top, right, bottom, cut):
    return ((left + cut, top), (right - cut, top), (right, top + cut),
            (right, bottom - cut), (right - cut, bottom), (left + cut, bottom),
            (left, bottom - cut), (left, top + cut), (left + cut, top))


def _rail_detail(draw, width, height, pad, shadow, light, opacity):
    # Each rail has metal seams with a rivet head and an inset highlight.
    for x in range(pad + 89, pad + width - 85, 54):
        for y in (pad - 2, pad + height + 2):
            draw.rectangle((x - 4, y - 2, x + 4, y + 2), fill=(*shadow, opacity))
            draw.line((x - 2, y - 1, x + 2, y - 1), fill=(*light, opacity), width=1)
    for y in range(pad + 87, pad + height - 84, 54):
        for x in (pad - 2, pad + width + 2):
            draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=(*shadow, opacity))
            draw.point((x - 1, y - 1), fill=(*light, opacity))


@lru_cache(maxsize=48)
def _metal_rails(width, height, theme, color, strong):
    pad = 7
    frame = Image.new('RGBA', (width + 2 * pad + 1, height + 2 * pad + 1))
    draw = ImageDraw.Draw(frame)
    shadow, base = METAL_TONES[theme]
    metal = _mixed(base, color, 0.41)
    mid = _mixed(shadow, metal, 0.56)
    light = _mixed(metal, (255, 235, 191), 0.37)
    opacity = 234 if strong else 174
    # The dark rim, raised metal, inward bevel and narrow lit face form one extrusion.
    for inset, tone, weight, amount in (
            (-5, (7, 12, 17), 3, opacity),
            (-2, shadow, 5, opacity),
            (-1, mid, 4, opacity),
            (1, metal, 2, opacity),
            (3, shadow, 3, opacity),
            (5, light, 1, opacity - 41)):
        left, top = pad + inset, pad + inset
        right, bottom = pad + width - inset, pad + height - inset
        cut = min(19, (bottom - top) // 4, (right - left) // 4)
        draw.line(_beveled_path(left, top, right, bottom, cut), fill=(*tone, amount),
                  width=weight, joint='curve')
    _rail_detail(draw, width, height, pad, shadow, light, opacity)
    # Inlaid corner plates remain visible and structurally sound without the atlas.
    for x, dx in ((pad, 1), (pad + width, -1)):
        for y, dy in ((pad, 1), (pad + height, -1)):
            path = ((x + 3 * dx, y + 36 * dy), (x + 3 * dx, y + 15 * dy),
                    (x + 15 * dx, y + 3 * dy), (x + 52 * dx, y + 3 * dy))
            draw.line(path, fill=(*mid, opacity), width=7, joint='curve')
            draw.line(path, fill=(*light, opacity), width=2, joint='curve')
            bolt = (x + 12 * dx, y + 12 * dy)
            draw.ellipse((bolt[0] - 3, bolt[1] - 3, bolt[0] + 3, bolt[1] + 3),
                         fill=(*shadow, opacity), outline=(*metal, opacity), width=1)
    return frame, pad


@lru_cache(maxsize=48)
def _ornate_corner(theme, color, size, pad, strong):
    crop = ImageOps.contain(_tile(_atlas(CORNER_ATLAS), theme), (size, size), Image.Resampling.LANCZOS)
    source = crop.convert('RGB')
    shadow, base = METAL_TONES[theme]
    metal = _mixed(base, color, 0.41)
    toned = ImageOps.colorize(ImageOps.grayscale(source), shadow, _mixed(metal, (255, 240, 211), 0.48))
    painted = Image.blend(source, toned, 0.37 if strong else 0.70).convert('RGBA')
    alpha = crop.getchannel('A')
    painted.putalpha(alpha)
    width, height = crop.size
    arm_x = alpha.crop((0, height * 3 // 4, width, height)).getbbox()
    arm_y = alpha.crop((width * 3 // 4, 0, width, height)).getbbox()
    rail_x = (arm_x[0] + arm_x[2]) // 2 if arm_x else width // 6
    rail_y = (arm_y[1] + arm_y[3]) // 2 if arm_y else height // 6
    outset_y = pad + 7
    corner = Image.new('RGBA', (size, size))
    corner.alpha_composite(painted, (pad - rail_x, outset_y - rail_y))
    alpha = corner.getchannel('A')
    # The horizontal and vertical arms meet over the bevel; the data interior stays empty.
    keep_x, keep_y = pad + 8, outset_y + 9
    boundary = (keep_x + 15, keep_y)
    ImageDraw.Draw(alpha).polygon((boundary, (corner.width, keep_y),
                                  (corner.width, corner.height), (keep_x, corner.height),
                                  (keep_x, keep_y + 15)), fill=0)
    if not strong:
        alpha = alpha.point(lambda value: round(value * 0.74))
    corner.putalpha(alpha)
    return corner


def add_frame_trim(layer, box, color, theme='hunter', *, strong=True):
    """Mount a palette-matched bevel and cast corner plates around one panel."""
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    color = tuple(color)
    rails, pad = _metal_rails(width, height, theme, color, strong)
    layer.alpha_composite(rails, (left - pad, top - pad))
    if not CORNER_ATLAS.is_file():
        return
    size = min(86, width // 3, height // 2)
    corner = _ornate_corner(theme, color, size, pad, strong)
    for on_right, on_bottom in ((False, False), (True, False), (False, True), (True, True)):
        tile = corner
        if on_right:
            tile = tile.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if on_bottom:
            tile = tile.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        x = right + pad + 1 - tile.width if on_right else left - pad
        outset_y = pad + 7
        y = bottom + outset_y + 1 - tile.height if on_bottom else top - outset_y
        layer.alpha_composite(tile, (x, y))


def add_portrait_halo(layer, x, y, size, color):
    halo = Image.new('RGBA', (size, size))
    glow = Image.new('RGBA', halo.size)
    ImageDraw.Draw(glow).ellipse((size * 0.14, size * 0.14, size * 0.86, size * 0.86),
                                fill=(*color, 117))
    halo.alpha_composite(glow.filter(ImageFilter.GaussianBlur(size * 0.13)))
    draw = ImageDraw.Draw(halo)
    for inset, opacity, width in ((0.025, 80, 1), (0.080, 178, 2), (0.145, 68, 1)):
        offset = round(size * inset)
        draw.arc((offset, offset, size - offset, size - offset), 165, 410,
                 fill=(*color, opacity), width=width)
    for dx, dy in ((0.16, 0.26), (0.83, 0.31), (0.75, 0.83)):
        cx, cy = int(size * dx), int(size * dy)
        draw.line((cx - 5, cy, cx + 5, cy), fill=(*color, 232), width=2)
        draw.line((cx, cy - 5, cx, cy + 5), fill=(*color, 190), width=2)
    layer.alpha_composite(halo, (x, y))


@lru_cache(maxsize=80)
def _role_ornament(camp, role_id, size):
    from role_frame_decor import ROLE_THEMES, _fit_emblem

    if f'{camp}:{role_id}' in ROLE_THEMES:
        return _fit_emblem(camp, role_id, size)
    return _emblem(camp, size)


def add_role_ornament(layer, camp, role_id, x, y, size):
    layer.alpha_composite(_role_ornament(camp, role_id, size), (x, y))
