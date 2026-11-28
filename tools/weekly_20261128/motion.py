"""Encode the complete report from separately rendered backgrounds and data plates."""

from concurrent.futures import ThreadPoolExecutor
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageOps


VIDEO_W, VIDEO_H, VIDEO_FPS = 1080, 1920, 24
PLATE_TOP = 240
DURATION = (6, 7, 6, 4.5, 4.5, 4.5, 4.5, 7, 8, 6, 6, 6, 6, 6, 6, 8)
MAP_TRACES = {
    '惊魂马戏团': ((False, 680, 220, 40), (True, 1395, 184, 46)),
    '惊魂火车站': ((True, 920, 300, 38), (False, 1310, 336, 44)),
    '惊魂码头': ((True, 1645, 120, 46), (False, 1702, 104, 46)),
    '惊魂不夜楼': ((True, 650, 193, 42), (False, 1480, 267, 47)),
}


def ffmpeg_path(name='ffmpeg'):
    """Resolve an installed FFmpeg executable, including the WinGet installation."""
    available = shutil.which(name)
    if available:
        return available
    executable = name + '.exe'
    roots = (Path(os.environ.get('LOCALAPPDATA', Path.home())), Path.home() / 'AppData/Local')
    for root in roots:
        packages = root / 'Microsoft/WinGet/Packages'
        for candidate in sorted(packages.glob(f'Gyan.FFmpeg*/ffmpeg-*/bin/{executable}'), reverse=True):
            if candidate.is_file():
                return str(candidate)
    raise FileNotFoundError(f'找不到 {name}，请检查本机 FFmpeg 安装。')


def _rgb(color):
    return ImageColor.getrgb(color) if isinstance(color, str) else tuple(color)


def _cubic(points, t):
    a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3
    return tuple(round(a * p + b * q + c * r + d * s) for p, q, r, s in zip(*points))


def _map_traces(layer, accent, traces):
    glaze = Image.new('RGBA', layer.size)
    broad = ImageDraw.Draw(glaze)
    thin = ImageDraw.Draw(layer)
    for left, start, height, reach in traces:
        def point(x, y):
            return (x if left else VIDEO_W - x, y)

        control = (point(-25, start), point(reach + 12, start + height * 0.35),
                   point(reach - 2, start + height * 0.61), point(-18, start + height))
        trace = [_cubic(control, i / 50) for i in range(51)]
        broad.line(trace, fill=(*accent, 112), width=18, joint='curve')
        for offset, light in ((0, 158), (8, 87), (15, 48)):
            path = [(x - offset if left else x + offset, y + offset * 2) for x, y in trace]
            thin.line(path[10:-10], fill=(*accent, light), width=2 if offset == 0 else 1)
        for i, r in ((13, 1), (20, 2), (26, 2), (33, 1), (38, 1)):
            x, y = trace[i]
            thin.ellipse((x - r, y - r, x + r, y + r), fill=(*accent, 148))
    layer.alpha_composite(glaze.filter(ImageFilter.GaussianBlur(9)))


def _atmosphere(accent, page_number, cover, map_traces=None):
    """Paint only the peripheral mist, embers and hand-shaped cover brush strokes."""
    layer = Image.new('RGBA', (VIDEO_W, VIDEO_H))
    draw = ImageDraw.Draw(layer)
    rng = random.Random(1128 + page_number)
    for i in range(48 if cover else 28):
        left = i % 2 == 0
        x = rng.randrange(12, 121 if cover else 70) if left else rng.randrange(936, VIDEO_W - 14)
        y = rng.randrange(240, VIDEO_H - 98)
        radius = rng.choice((1, 1, 1, 2, 3))
        opacity = rng.randrange(44, 120) if cover else rng.randrange(37, 100)
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(*accent, opacity))

    if cover:
        guides = (
            ((-167, 1695), (138, 1757), (413, 1590), (485, 1452)),
            ((721, 1923), (929, 1649), (1135, 1538), (1243, 1190)),
        )
        for index, points in enumerate(guides):
            curve = [_cubic(points, i / 95) for i in range(96)]
            streak = Image.new('RGBA', layer.size)
            brush = ImageDraw.Draw(streak)
            for i, (first, second) in enumerate(zip(curve, curve[1:])):
                t = i / 94
                taper = math.sin(math.pi * t) ** 0.6
                brush.line((first, second), fill=(13, 24, 42, round(120 * taper)),
                           width=max(1, round((45 if index == 0 else 25) * taper)))
            layer.alpha_composite(streak.filter(ImageFilter.GaussianBlur(3.5)))
            draw.line([(x, y - 8) for x, y in curve[6:-5]], fill=(*accent, 104), width=2)
            for i in range(17, 80, 5):
                x, y = curve[i]
                x += rng.randint(-22, 22)
                y += rng.randint(-20, 18)
                draw.ellipse((x, y, x + 2, y + 2), fill=(*accent, rng.randint(69, 144)))
    elif map_traces is not None:
        _map_traces(layer, accent, map_traces)
    return layer


def _spark(accent):
    """A small corner spark for the complete outline."""
    size = (20, 20)
    width, height = size
    glow = Image.new('RGBA', size)
    draw = ImageDraw.Draw(glow)
    draw.ellipse((2, 3, width - 3, height - 4), fill=(*accent, 224))
    glow = glow.filter(ImageFilter.GaussianBlur(3.1))
    draw = ImageDraw.Draw(glow)
    cx, cy = width // 2, height // 2
    core = (255, 247, 230, 238)
    draw.polygon(((cx - 7, cy), (cx - 2, cy - 2), (cx, cy - 7), (cx + 2, cy - 2),
                  (cx + 7, cy), (cx + 2, cy + 2), (cx, cy + 7), (cx - 2, cy + 2)), fill=core)
    return glow


def _overlay(filters, bottom, image, output, x, y, begin=None, end=None):
    timeline = '' if begin is None else f":enable='between(t,{begin:.5f},{end:.5f})'"
    filters.append(f"[{bottom}][{image}]overlay=x='{x}':y='{y}':format=yuv420"
                   f':eof_action=repeat:repeatlast=1{timeline}[{output}]')


def _victory_beam(accent):
    """A long, bright sweep with a tinted tail that stays on the winning edge."""
    size = (162, 24)
    mask = Image.new('L', size)
    ImageDraw.Draw(mask).ellipse((1, 2, 160, 21), fill=245)
    frame = Image.new('RGBA', size, (*accent, 0))
    frame.putalpha(mask.filter(ImageFilter.GaussianBlur(4)))
    draw = ImageDraw.Draw(frame)
    draw.polygon(((5, 12), (114, 9), (159, 12), (114, 15)), fill=(*accent, 249))
    draw.polygon(((35, 12), (119, 10), (153, 12), (116, 13)), fill=(255, 252, 238, 255))
    for x, y, r in ((42, 5, 1), (94, 19, 1), (136, 7, 2)):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(*accent, 231))
    return frame


def _victory_ring(width, height, accent):
    """Build the luminous border and corner sparks with an empty data interior."""
    pad = 18
    size = (width + 2 * pad, height + 2 * pad)
    mask = Image.new('L', size)
    rails = (pad - 5, pad - 5, pad + width + 4, pad + height + 4)
    ImageDraw.Draw(mask).rounded_rectangle(rails, radius=25, outline=255, width=11)
    mask = mask.filter(ImageFilter.GaussianBlur(8))
    ImageDraw.Draw(mask).rounded_rectangle((pad + 5, pad + 5, pad + width - 6, pad + height - 6),
                                           radius=17, fill=0)
    ring = Image.new('RGBA', size, (*accent, 0))
    ring.putalpha(mask)
    draw = ImageDraw.Draw(ring)
    draw.rounded_rectangle(rails, radius=25, outline=(*accent, 246), width=4)
    outer_rail = (pad - 10, pad - 10, pad + width + 9, pad + height + 9)
    draw.rounded_rectangle(outer_rail, radius=30, outline=(*accent, 150), width=2)
    for x, y, dx, dy in ((pad + 29, pad - 5, 1, -1),
                         (pad + width - 31, pad + height + 4, -1, 1)):
        white = (255, 251, 236, 252)
        draw.line((x, y, x + 63 * dx, y), fill=white, width=2)
        draw.line((x + 12 * dx, y - 5 * dy, x + 44 * dx, y - 5 * dy), fill=(*accent, 212), width=2)
        draw.polygon(((x - 7, y), (x, y - 5), (x + 7, y), (x, y + 5)), fill=white)
        for a, b in ((11, 8), (22, 12), (33, 9)):
            cx, cy = x + a * dx, y + b * dy
            draw.ellipse((cx - 1, cy - 1, cx + 1, cy + 1), fill=(*accent, 233))
    return ring, pad


def _victory_layers(effect, index, work, inputs, filters, base, duration):
    left, top, right, bottom = effect['box']
    top += PLATE_TOP
    bottom += PLATE_TOP
    width, height = right - left, bottom - top
    color = _rgb(effect['color'])
    ring, pad = _victory_ring(width, height, color)
    beam = _victory_beam(color)
    for name, sprite in (('bloom', ring), ('horizontal', beam),
                         ('vertical', beam.transpose(Image.Transpose.ROTATE_270))):
        path = work / f'victory-{name}-{index}.png'
        sprite.save(path)
        inputs.append(path)
    bloom, horizontal, vertical = range(len(inputs) - 3, len(inputs))
    start = min(0.56, duration * 0.17)
    travel = min(2.75, duration * 0.64)
    dim = start + travel - 0.18
    fade = min(0.74, duration - dim - 0.02)
    bloom_label = f'victory_bloom{index}'
    filters.append(f'[{bloom}:v]format=rgba,loop=loop=-1:size=1:start=0,setpts=N/{VIDEO_FPS}/TB,'
                   f'fade=t=in:st={start - 0.14:.5f}:d=0.24:alpha=1,'
                   f'fade=t=out:st={dim:.5f}:d={fade:.5f}:alpha=1[{bloom_label}]')
    active = f'victory_frame{index}'
    _overlay(filters, base, bloom_label, active, str(left - pad), str(top - pad),
             max(0, start - 0.14), dim + fade)

    top_beam, bottom_beam = f'victory_top{index}', f'victory_bottom{index}'
    right_beam, left_beam = f'victory_right{index}', f'victory_left{index}'
    filters.append(f'[{horizontal}:v]split=2[{top_beam}][{bottom_beam}]')
    filters.append(f'[{vertical}:v]split=2[{right_beam}][{left_beam}]')
    wide = travel * width / (2 * (width + height))
    tall = travel * height / (2 * (width + height))
    next_start = start
    for step, (label, span) in enumerate(((top_beam, wide), (right_beam, tall),
                                          (bottom_beam, wide), (left_beam, tall))):
        fraction = f'clip((t-{next_start:.5f})/{span:.5f},0,1)'
        x0 = f'{left - 6}+max(0,{width + 12}-overlay_w)*{fraction}'
        x1 = f'{right + 6}-overlay_w-max(0,{width + 12}-overlay_w)*{fraction}'
        y0 = f'{top - 6}+max(0,{height + 12}-overlay_h)*{fraction}'
        y1 = f'{bottom + 6}-overlay_h-max(0,{height + 12}-overlay_h)*{fraction}'
        positions = ((x0, f'{top - 7}-overlay_h/2'), (f'{right + 7}-overlay_w/2', y0),
                     (x1, f'{bottom + 7}-overlay_h/2'), (f'{left - 7}-overlay_w/2', y1))
        x, y = positions[step]
        output = f'victory_rail{index}_{step}'
        _overlay(filters, active, label, output, x, y, next_start, next_start + span)
        active = output
        next_start += span
    return active


def _selection_rail(width, height, accent):
    """A thin halo sized for a ranking row, with a completely transparent middle."""
    size = (width + 1, height + 1)
    mask = Image.new('L', size)
    outline = (2, 2, width - 2, height - 2)
    radius = min(10, height // 3)
    ImageDraw.Draw(mask).rounded_rectangle(outline, radius, outline=208, width=3)
    mask = mask.filter(ImageFilter.GaussianBlur(1.65))
    ImageDraw.Draw(mask).rounded_rectangle((5, 5, width - 5, height - 5), max(1, radius - 2), fill=0)
    rail = Image.new('RGBA', size, (*accent, 0))
    rail.putalpha(mask)
    draw = ImageDraw.Draw(rail)
    draw.rounded_rectangle(outline, radius, outline=(*accent, 192), width=1)
    for x, y, direction in ((radius + 6, 2, 1), (width - radius - 6, height - 2, -1)):
        draw.line((x, y, x + 32 * direction, y), fill=(*accent, 233), width=2)
        draw.line((x, y, x + 11 * direction, y), fill=(244, 251, 253, 222), width=1)
    return rail


def _secondary_sweep(effect, index, work, inputs, filters, base, duration):
    """Send one subdued highlight along the top bevel, outside the row contents."""
    left, top, right, _ = effect['box']
    span = right - left
    width = min(60, max(7, span // 2))
    color = _rgb(effect['color'])
    mask = Image.new('L', (width, 5))
    draw = ImageDraw.Draw(mask)
    draw.ellipse((0, 0, width - 1, 4), fill=118)
    draw.line((width // 4, 2, 3 * width // 4, 2), fill=199)
    gleam = Image.new('RGBA', mask.size, (*color, 0))
    gleam.putalpha(mask.filter(ImageFilter.GaussianBlur(0.65)))
    sprite = work / f'secondary-{index}.png'
    gleam.save(sprite)
    inputs.append(sprite)
    delay = (effect.get('rank', 2) - 2) * 0.46 + effect.get('track', 0) * 0.18
    start = min(duration * 0.54, 2.74) + delay
    travel = min(0.66, duration * 0.14)
    start = min(start, max(0, duration - travel - 0.16))
    progress = f'clip((t-{start:.5f})/{travel:.5f},0,1)'
    x = f'{left}+({span}-overlay_w)*{progress}'
    label = f'secondary{index}'
    _overlay(filters, base, f'{len(inputs) - 1}:v', label, x, str(top + PLATE_TOP - 3),
             start, start + travel)
    return label


def _effect_layers(effect, index, work, inputs, filters, base, duration):
    if effect.get('kind') == 'victory':
        return _victory_layers(effect, index, work, inputs, filters, base, duration)
    if effect.get('kind') == 'secondary':
        return _secondary_sweep(effect, index, work, inputs, filters, base, duration)

    x0, y0, x1, y1 = effect['box']
    compact = y1 - y0 <= 60
    # Follow the outer rail so the bright pixel never enters the data area.
    pad = 2 if compact else 4
    x0, x1, y0, y1 = x0 - pad, x1 + pad, y0 + PLATE_TOP - pad, y1 + PLATE_TOP + pad
    width, height = x1 - x0, y1 - y0
    bright = _rgb(effect['color'])
    beam = _victory_beam(bright).resize((min(144, width), 9 if compact else 11), Image.Resampling.LANCZOS)
    spark_size = 7 if compact else 13
    glint = _spark(bright).resize((spark_size, spark_size), Image.Resampling.LANCZOS)
    for name, art in (('spark', glint), ('beam', beam), ('rail', _selection_rail(width, height, bright))):
        sprite = work / f'{name}-{index}.png'
        art.save(sprite)
        inputs.append(sprite)
    glint_input, beam_input, rail_input = range(len(inputs) - 3, len(inputs))
    start = min(duration * 0.17, 0.76 + 0.23 * effect.get('track', index % 2))
    travel = min(2.35, max(0.6, duration - start - 0.24))
    dim = start + travel - 0.18
    fade = min(0.69, duration - dim - 0.02)
    pulse = f'pulse{index}'
    filters.append(f'[{rail_input}:v]format=rgba,loop=loop=-1:size=1:start=0,setpts=N/{VIDEO_FPS}/TB,'
                   f'fade=t=in:st={max(0, start - 0.14):.5f}:d=0.22:alpha=1,'
                   f'fade=t=out:st={dim:.5f}:d={fade:.5f}:alpha=1[{pulse}]')
    border = f'border{index}'
    _overlay(filters, base, pulse, border, str(x0), str(y0), max(0, start - 0.14), dim + fade)
    distance = f'(clip((t-{start:.5f})/{travel:.5f},0,1)*{2 * (width + height)})'
    x = f'{x0}+clip({distance},0,{width})-clip({distance}-{width + height},0,{width})-overlay_w/2'
    y = f'{y0}+clip({distance}-{width},0,{height})-clip({distance}-{2 * width + height},0,{height})-overlay_h/2'
    across_top = travel * width / (2 * (width + height))
    top_beam, bottom_beam = f'beam_top{index}', f'beam_bottom{index}'
    filters.append(f'[{beam_input}:v]split=2[{top_beam}][{bottom_beam}]')
    top_x = f'clip({x0}+{distance}-overlay_w/2,{x0},{x1}-overlay_w)'
    bottom_x = f'clip({x1}-({distance}-{width + height})-overlay_w/2,{x0},{x1}-overlay_w)'
    top_pass, bottom_pass = f'top_rail{index}', f'bottom_rail{index}'
    _overlay(filters, border, top_beam, top_pass, top_x, f'{y0}-overlay_h/2', start, start + across_top)
    bottom_start = start + travel / 2
    _overlay(filters, top_pass, bottom_beam, bottom_pass, bottom_x, f'{y1}-overlay_h/2',
             bottom_start, bottom_start + across_top)
    label = f'effect{index}'
    _overlay(filters, bottom_pass, f'{glint_input}:v', label, x, y, start, start + travel)
    return label


def _encode_page(page, index, work, executable, duration, cover_motion=None):
    work.mkdir()
    width, height = VIDEO_W, VIDEO_H
    cover = index == 0 and page['file'].startswith('01_')
    external_cover = cover and cover_motion is not None
    foreground_path = work / 'foreground.png'
    page['foreground'].save(foreground_path, compress_level=1)

    if external_cover:
        inputs = [cover_motion, foreground_path]
        filters = [f'[0:v:0]setpts=PTS-STARTPTS,scale={width}:{height}:'
                   'force_original_aspect_ratio=increase:force_divisible_by=2,'
                   f'crop={width}:{height},setsar=1,fps={VIDEO_FPS},format=yuv420p,'
                   f'tpad=stop_mode=clone:stop_duration={duration:g}[background]']
        backdrop = 'background'
    else:
        size = (width, height) if cover else (width + 46, height + 64)
        scene_path = work / 'scene.png'
        scene = ImageOps.fit(page['background'].convert('RGB'), size, Image.Resampling.LANCZOS)
        # PNG compression level one preserves flat chart layers while keeping preprocessing quick.
        scene.save(scene_path, compress_level=1)
        atmosphere_path = work / 'atmosphere.png'
        map_traces = next((traces for name, traces in MAP_TRACES.items() if name in page['file']), None)
        _atmosphere(_rgb(page['accent']), index, cover, map_traces).save(atmosphere_path, compress_level=1)
        inputs = [scene_path, foreground_path, atmosphere_path]

        if cover:
            total = duration * VIDEO_FPS
            # Slow start, then a measured push toward the hand and stone pin in the composition.
            filters = [f"[0:v]format=yuv420p,zoompan=z='1+0.105*(1-cos(PI*min(on/{total:.3f},1)))/2'"
                       f":x='(iw-iw/zoom)*0.47':y='(ih-ih/zoom)*0.56':d={round(total)}"
                       f':s={width}x{height}:fps={VIDEO_FPS}[background]']
            _overlay(filters, 'background', '2:v', 'air',
                     f'-17+20*sin(PI*t/{duration:.4f})', f'32-63*t/{duration:.4f}')
        else:
            frame_cache = f'format=yuv420p,loop=loop=-1:size=1:start=0,setpts=N/{VIDEO_FPS}/TB'
            filters = [f"[0:v]{frame_cache},crop={width}:{height}"
                       f":x='22+13*sin(2*PI*t/{duration:.4f})'"
                       f":y='30+12*cos(2*PI*t/{duration:.4f})'[background]"]
            _overlay(filters, 'background', '2:v', 'air',
                     f'7*sin(PI*t/{duration:.4f})', f'24-34*t/{duration:.4f}')
        backdrop = 'air'

    _overlay(filters, backdrop, '1:v', 'plate', '0', str(PLATE_TOP))
    effects = page.get('effects') or ([page['effect']] if 'effect' in page else [])
    active = 'plate'
    for effect_index, effect in enumerate(effects if not external_cover else []):
        active = _effect_layers(effect, effect_index, work, inputs, filters, active, duration)

    clip = work.parent / f'{index:02d}.mp4'
    command = [executable, '-hide_banner', '-nostdin', '-loglevel', 'error', '-y',
               '-filter_complex_threads', '1']
    for input_index, item in enumerate(inputs):
        if input_index != 0 or not external_cover:
            command.extend(('-framerate', str(VIDEO_FPS)))
        command.extend(('-i', str(item)))
    command.extend(('-filter_complex', ';'.join(filters), '-map', f'[{active}]',
                    '-t', str(duration), '-an', '-c:v', 'libx264', '-preset', 'veryfast',
                    '-crf', '19', '-pix_fmt', 'yuv420p', '-threads', '4',
                    '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', str(clip)))
    subprocess.run(command, check=True)
    return clip


def render_video(pages, destination, cover_motion=None):
    """Render the report with fixed text above separate backgrounds and optional cover footage."""
    pages = list(pages)
    if not pages:
        raise ValueError('动态周报没有页面。')
    if cover_motion is not None:
        cover_motion = Path(cover_motion).resolve(strict=True)
        if not cover_motion.is_file():
            raise ValueError(f'封面视频路径不是文件：{cover_motion}')
        if not pages[0]['file'].startswith('01_'):
            raise ValueError('使用封面视频时，第一页必须是封面。')
    destination = Path(destination).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    executable = ffmpeg_path()
    workers = min(3, len(pages), max(1, (os.cpu_count() or 4) // 4))
    with tempfile.TemporaryDirectory(prefix='.weekly-motion-', dir=destination.parent) as directory:
        work = Path(directory)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            complete = [pool.submit(_encode_page, page, index, work / f'page-{index:02d}', executable,
                                    DURATION[index] if index < len(DURATION) else 6, cover_motion)
                        for index, page in enumerate(pages)]
            clips = [task.result() for task in complete]
        ordering = work / 'order.txt'
        ordering.write_text(''.join(f"file '{clip.name}'\n" for clip in clips), encoding='ascii')
        final = work / 'weekly.mp4'
        subprocess.run([executable, '-hide_banner', '-nostdin', '-loglevel', 'error', '-y',
                        '-f', 'concat', '-safe', '1', '-i', str(ordering), '-c', 'copy',
                        '-movflags', '+faststart', str(final)], check=True)
        final.replace(destination)
    return destination
