"""Composite MiniMax-H3 dynamic backgrounds with transparent HTML/CSS weekly overlays."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
HTML_DEBUG_DIR = ROOT / 'outputs/weekly_images/2026-11-20/20261120_123210_周报十五图_HTML重绘/html_debug'
DEMO_DIR = ROOT / 'outputs/weekly_video/2026-11-20_h3_demo'
OVERLAY_DIR = DEMO_DIR / 'overlays'

CHROME_CANDIDATES = [
    Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe'),
    Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'),
]

TRANSPARENT_OVERRIDE_CSS = """
html, body, .page {
  background: transparent !important;
}
.bg-art {
  display: none !important;
}
.page--standard .bg-scrim {
  background:
    radial-gradient(ellipse 900px 1160px at 38% 48%, rgba(6, 15, 22, 0.68) 0%, rgba(6, 15, 22, 0.44) 58%, rgba(5, 11, 17, 0.14) 100%),
    linear-gradient(90deg, rgba(5, 13, 19, 0.68) 0%, rgba(5, 13, 19, 0.46) 66%, rgba(5, 11, 16, 0.16) 86%, rgba(4, 9, 14, 0.24) 100%),
    linear-gradient(180deg, rgba(4, 10, 15, 0.48) 0%, rgba(4, 10, 15, 0.04) 20%, rgba(4, 10, 15, 0.06) 80%, rgba(4, 10, 15, 0.42) 100%) !important;
}
.page--cover .bg-scrim {
  background:
    linear-gradient(180deg, rgba(16, 10, 32, 0.78) 0%, rgba(16, 10, 32, 0.42) 26%, rgba(12, 8, 26, 0.02) 48%, rgba(8, 6, 18, 0.08) 100%) !important;
}
"""

PAGES = [
    ('01_封面_2026-11-20.html', '01_overlay.png', 'cover_band_live.mp4', '01_动态封面_合成.mp4'),
    ('03_追捕出场率_2026-11-20.html', '03_overlay.png', 'bg_night_courtyard.mp4', '03_动态追捕巅峰榜_合成.mp4'),
    ('05_追捕组合_2026-11-20.html', '05_overlay.png', 'bg_night_courtyard.mp4', '05_动态追捕热门搭档_合成.mp4'),
]


def find_browser() -> str:
    for p in CHROME_CANDIDATES:
        if p.is_file():
            return str(p)
    raise FileNotFoundError('No local Chrome or Edge found.')


def find_ffmpeg() -> str:
    exe = shutil.which('ffmpeg')
    if exe:
        return exe
    raise FileNotFoundError('ffmpeg not found in PATH.')


def render_transparent_overlays() -> None:
    OVERLAY_DIR.mkdir(parents=True, exist_ok=True)
    exe = find_browser()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe, headless=True)
        page = browser.new_page(viewport={'width': 1080, 'height': 1440}, device_scale_factor=1)
        for html_name, overlay_name, _, _ in PAGES:
            html_path = HTML_DEBUG_DIR / html_name
            page.goto(html_path.resolve().as_uri(), wait_until='load')
            page.add_style_tag(content=TRANSPARENT_OVERRIDE_CSS)
            page.evaluate('() => document.fonts.ready')
            out_png = OVERLAY_DIR / overlay_name
            page.screenshot(path=str(out_png), omit_background=True)
            print('OVERLAY OK:', out_png.name)
        browser.close()


def composite_videos() -> None:
    ffmpeg = find_ffmpeg()
    outputs = []
    for _, overlay_name, bg_name, out_name in PAGES:
        bg_mp4 = DEMO_DIR / bg_name
        overlay_png = OVERLAY_DIR / overlay_name
        out_mp4 = DEMO_DIR / out_name
        cmd = [
            ffmpeg, '-y',
            '-i', str(bg_mp4),
            '-i', str(overlay_png),
            '-filter_complex',
            '[0:v]scale=1080:1440:flags=lanczos,unsharp=3:3:0.35:3:3:0.0,setsar=1[bg];[bg][1:v]overlay=0:0:format=auto[v]',
            '-map', '[v]',
            '-map', '0:a?',
            '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-pix_fmt', 'yuv420p',
            '-c:a', 'aac', '-b:a', '192k',
            '-movflags', '+faststart',
            str(out_mp4),
        ]
        subprocess.run(cmd, check=True)
        print('COMPOSED OK:', out_mp4.name, out_mp4.stat().st_size)
        outputs.append(out_mp4)

    # Combine 3 clips with smooth 0.6s video & audio crossfade into a 14.3s preview reel
    reel_mp4 = DEMO_DIR / '00_三页连播样片_动态融合.mp4'
    cmd_reel = [
        ffmpeg, '-y',
        '-i', str(outputs[0]),
        '-i', str(outputs[1]),
        '-i', str(outputs[2]),
        '-filter_complex',
        (
            '[0:v][1:v]xfade=transition=fade:duration=0.6:offset=4.55[v01];'
            '[v01][2:v]xfade=transition=fade:duration=0.6:offset=9.10[vout];'
            '[0:a][1:a]acrossfade=d=0.6:c1=tri:c2=tri[a01];'
            '[a01][2:a]acrossfade=d=0.6:c1=tri:c2=tri[aout]'
        ),
        '-map', '[vout]',
        '-map', '[aout]',
        '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', '-b:a', '192k',
        '-movflags', '+faststart',
        str(reel_mp4),
    ]
    subprocess.run(cmd_reel, check=True)
    print('REEL OK:', reel_mp4.name, reel_mp4.stat().st_size)


if __name__ == '__main__':
    render_transparent_overlays()
    composite_videos()
