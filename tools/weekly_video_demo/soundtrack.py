"""Offline Mandarin narration, cue timing and a small original synth score."""

import math
import wave

import numpy as np


RATE = 48000
FPS = 30
MINIMUM_HOLDS = (4.3, 6.0, 6.6, 7.1, 5.1, 6.7, 5.1)
LINES = (
    (("矿工和行刑官，谁才是逃生第一？", "矿工和行刑官，谁才是逃生第一？"),),
    (("合并四批公开战绩，按对局去重。", "合并 4 批公开战绩，按对局去重。"),
     ("最后留下九千三百零九场有效对局。", "最后留下 9,309 场有效对局。")),
    (("算上所有逃生者，矿工第一。", "算上所有逃生者，矿工第一。"),
     ("第二的报童和第三的行刑官，只差四次出场。", "报童第二，行刑官第三，只差 4 次出场。")),
    (("只看榜前玩家自己的战绩，答案就不一样了。", "只看榜前玩家自己的战绩，答案就不一样了。"),
     ("行刑官排第一，矿工排第五。", "行刑官排第一，矿工排第五。")),
    (("再看追捕方。每三个追捕席位里，约有一个是礼温。", "每 3 个追捕席位里，约有 1 个是礼温。"),),
    (("谁和礼温搭档最多？是影爪。", "谁和礼温搭档最多？是影爪。"),
     ("两人同场两千三百三十六次，约每四场一次。", "两人同场 2,336 次，约每 4 场一次。")),
    (("想看你的角色排第几？完整榜单，就在这期十图周报。", "想看你的角色排第几？完整榜单就在本期十图周报。"),),
)


def make_voice():
    import win32com.client as com

    speaker = com.Dispatch('SAPI.SpVoice')
    for name in ('Speech_OneCore/Voices/Tokens/MSTTS_V110_zhCN_YaoyaoM',
                 'Speech/Voices/Tokens/TTS_MS_ZH-CN_HUIHUI_11.0'):
        try:
            token = com.Dispatch('SAPI.SpObjectToken')
            token.SetId(('HKEY_LOCAL_MACHINE/SOFTWARE/Microsoft/' + name).replace('/', chr(92)), '', False)
            speaker.Voice = token
            speaker.Rate = 1
            return speaker
        except Exception:
            continue
    raise RuntimeError('生成旁白需要 Windows 本地中文语音：瑶瑶或慧慧。')


def speak(speaker, words, path):
    import win32com.client as com

    stream = com.Dispatch('SAPI.SpFileStream')
    stream.Open(str(path.resolve()), 3, False)
    try:
        speaker.AudioOutputStream = stream
        speaker.Speak(words, 0)
    finally:
        stream.Close()
    with wave.open(str(path), 'rb') as source:
        if source.getsampwidth() != 2:
            raise ValueError('Expected a 16-bit PCM voice')
        rate = source.getframerate()
        samples = np.frombuffer(source.readframes(source.getnframes()), '<i2').astype('f') / 32768
        samples = samples.reshape(-1, source.getnchannels()).mean(axis=1)
    active = np.flatnonzero(np.abs(samples) > .008)
    if not len(active):
        raise ValueError(f'Empty voice cue: {words}')
    samples = samples[max(0, active[0] - int(rate * .038)):active[-1] + int(rate * .09)]
    size = round(len(samples) * RATE / rate)
    samples = np.interp(np.arange(size) * rate / RATE, np.arange(len(samples)), samples).astype('f')
    samples *= min(.82 / np.max(np.abs(samples)), .145 / max(.001, np.sqrt(np.mean(samples ** 2))))
    return samples


def compose_score(duration, cuts):
    music = np.zeros((round(duration * RATE), 2), dtype='f')
    random = np.random.default_rng(1114)
    beat = 60 / 104

    def layer(start, sound, pan=0):
        offset = round(start * RATE)
        count = min(len(sound), len(music) - offset)
        if count > 0:
            music[offset:offset + count] += sound[:count, None] * np.array([1 - pan, 1 + pan], dtype='f') * .7

    def tone(note, length, kind):
        clock = np.arange(round(length * RATE)) / RATE
        phase = 2 * math.pi * 440 * 2 ** ((note - 69) / 12) * clock
        if kind == 'felt':
            env = (1 - np.exp(-clock * 135)) * np.exp(-clock * 3.5)
            sound = (.8 * np.sin(phase) + .21 * np.sin(phase * 2.002) + .08 * np.sin(phase * 3.005)) * env
        elif kind == 'pad':
            env = np.minimum(clock / .42, 1) * np.minimum((length - clock) / .6, 1)
            sound = (np.sin(phase) + .28 * np.sin(phase * 1.003) + .13 * np.sin(phase * 2.001)) * env
        else:
            sound = (np.sin(phase) + .13 * np.sin(phase * 2)) * (1 - np.exp(-clock * 38)) * np.exp(-clock * 2.2)
        ramp = min(len(clock), int(.035 * RATE))
        sound[-ramp:] *= np.linspace(1, 0, ramp)
        return sound.astype('f')

    harmony = ((38, (53, 57, 64), (74, 69, 76)), (34, (53, 57, 62), (72, 69, 65)),
               (41, (57, 60, 67), (76, 72, 67)), (36, (52, 55, 62), (74, 67, 64)))
    for bar in range(math.ceil(duration / (4 * beat))):
        start = 4 * beat * bar
        root, chord, melody = harmony[bar % len(harmony)]
        for index, note in enumerate(chord):
            layer(start, tone(note, 4.3 * beat, 'pad') * .011, (-.32, .19, .38)[index])
        for pulse in (0, 2.5):
            layer(start + beat * pulse, tone(root, 1.15, 'bass') * .059)
        for index, pulse in enumerate((.5, 1.75, 3.25)):
            phrase = tone(melody[index], 1.18, 'felt') * (.053 if index == 0 else .037)
            layer(start + beat * pulse, phrase, (-.35, .3, -.12)[index])
            layer(start + beat * (pulse + .58), phrase * .24, .32)
        for pulse in (1, 3):
            noise = random.normal(0, 1, int(.095 * RATE)); clock = np.arange(len(noise)) / RATE
            brush = np.diff(noise, prepend=0) * np.exp(-clock * 64) * .009
            layer(start + pulse * beat, brush, .18)
    for cut in cuts[1:]:
        length = .28
        clock = np.arange(int(RATE * length)) / RATE
        noise = np.convolve(random.normal(0, .14, len(clock)), np.ones(17) / 17, 'same')
        layer(cut - .17, noise * (np.sin(np.pi * clock / length) ** 2) * .9, -.18)
        layer(cut + .02, tone(81, .42, 'felt') * .063, .2)
    return music


def timestamp(seconds):
    millis = round(seconds * 1000)
    return f'{millis // 3600000:02d}:{millis // 60000 % 60:02d}:{millis // 1000 % 60:02d},{millis % 1000:03d}'


def produce_audio(scratch, srt_path):
    speaker = make_voice()
    timeline, stems, subtitle_file = [], [], []
    origin = 0
    for index, phrases in enumerate(LINES):
        local = .38 if index else .50
        cues = []
        for words, caption in phrases:
            samples = speak(speaker, words, scratch / f'voice-{len(stems):02d}.wav')
            end = local + len(samples) / RATE
            stems.append((origin / FPS + local, samples))
            cues.append((local - .045, end + .09, caption))
            subtitle_file.append(f'{len(stems)}\n{timestamp(origin / FPS + local - .045)} --> {timestamp(origin / FPS + end + .09)}\n{caption}\n')
            local = end + .19
        frames = math.ceil(max(MINIMUM_HOLDS[index], local + (.92 if index == len(LINES) - 1 else .38)) * FPS)
        timeline.append((origin, frames, cues))
        origin += frames
    srt_path.write_text('\n'.join(subtitle_file), encoding='utf-8-sig')
    duration = origin / FPS
    track = compose_score(duration, [item[0] / FPS for item in timeline])
    duck = np.ones(len(track), dtype='f')
    for start, samples in stems:
        offset = round(start * RATE)
        end = offset + len(samples)
        attack, release = min(offset, round(.12 * RATE)), min(len(track) - end, round(.25 * RATE))
        duck[offset - attack:offset] = np.minimum(duck[offset - attack:offset], np.linspace(1, .48, attack))
        duck[offset:end] = .48
        duck[end:end + release] = np.minimum(duck[end:end + release], np.linspace(.48, 1, release))
    track *= duck[:, None]
    for start, samples in stems:
        offset = round(start * RATE)
        track[offset:offset + len(samples)] += samples[:, None]
    fade = int(RATE * .7)
    track[:RATE // 12] *= np.linspace(0, 1, RATE // 12)[:, None]
    track[-fade:] *= np.linspace(1, 0, fade)[:, None]
    track *= min(1.12, .90 / max(.001, np.max(np.abs(track))))
    target = scratch / 'mix.wav'
    with wave.open(str(target), 'wb') as stream:
        stream.setparams((2, 2, RATE, 0, 'NONE', 'not compressed'))
        stream.writeframes((track * 32767).astype('<i2').tobytes())
    return timeline, target
