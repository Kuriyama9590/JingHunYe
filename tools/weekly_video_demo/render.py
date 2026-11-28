"""Render the standalone weekly video without touching the original publication."""

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

from graphics import ACCENTS, HEIGHT, ROOT, SECTIONS, WIDTH, Edition, wipe
from soundtrack import FPS, produce_audio


STEM = '惊魂夜巅峰周报_2026-11-14_demo'
DEFAULT_OUT = ROOT / 'outputs/reproduced/weekly_video/2026-11-14'


def chapter_file(timeline, target):
    titles = ('矿工还是行刑官？','四批样本怎么数','全员逃生出场榜','只看榜前本人','追捕方出场榜','最常同场的搭档','本期十图原刊')
    blocks = [';FFMETADATA1', 'title=惊魂夜巅峰周报｜2026.11.14', 'artist=惊魂夜数据站']
    for (start,frames,_), title in zip(timeline,titles):
        blocks.extend(['[CHAPTER]',f'TIMEBASE=1/{FPS}',f'START={start}',f'END={start+frames}',f'title={title}'])
    target.write_text('\n'.join(blocks)+'\n',encoding='utf-8')


def render(output):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('需要 FFmpeg（包含 libx264 与 AAC 编码器）')
    output = output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.weekly-video-',dir=output) as staging:
        scratch = Path(staging)
        captions = scratch / (STEM+'.srt')
        video = scratch / (STEM+'.mp4')
        cover = scratch / (STEM+'_封面.jpg')
        timeline, sound = produce_audio(scratch,captions)
        edition = Edition(timeline)
        chapters = scratch/'chapters.txt'
        chapter_file(timeline,chapters)
        poster = edition.opening(1.65)
        edition.chrome(poster,0,1.65,timeline[0][1]/FPS)
        poster.save(cover,quality=94,subsampling=0,optimize=True)
        command = [ffmpeg,'-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24',
                   '-s:v',f'{WIDTH}x{HEIGHT}','-framerate',str(FPS),'-i','pipe:0','-i',str(sound),
                   '-f','ffmetadata','-i',str(chapters),'-map','0:v:0','-map','1:a:0','-map_metadata','2','-map_chapters','2',
                   '-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p','-colorspace','bt709',
                   '-color_primaries','bt709','-color_trc','bt709','-c:v','libx264','-preset','veryfast','-crf','18',
                   '-threads','6','-g',str(FPS*2),'-c:a','aac','-b:a','192k','-ar','48000','-metadata:s:a:0','language=zho',
                   '-movflags','+faststart',str(video)]
        process = subprocess.Popen(command,stdin=subprocess.PIPE)
        try:
            previous = None
            for index,(_,frames,cues) in enumerate(timeline):
                for frame in range(frames):
                    clock = frame/FPS
                    image = edition.scene(index,clock)
                    if previous is not None and frame < 10:
                        image = wipe(previous,image,(frame+1)/10,ACCENTS[index])
                    if frame==frames-1:
                        previous = image.copy()
                    edition.chrome(image,index,clock,frames/FPS)
                    edition.caption(image,index,clock,cues)
                    process.stdin.write(image.tobytes())
                print(f'{index+1:02d}/07  {SECTIONS[index]}',flush=True)
            process.stdin.close()
            if process.wait() != 0:
                raise RuntimeError('FFmpeg 未能完成视频编码')
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        for file in (video,cover,captions):
            file.replace(output/file.name)
    return output/(STEM+'.mp4')


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=DEFAULT_OUT)
    print(render(parser.parse_args().output))
