"""Copy generated sprite atlases and extract their unmodified transparent cells."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from role_frame_decor import ROLE_THEMES

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / 'collector/data/role_frame_assets'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(hunter, survivor_a, survivor_b, output=OUTPUT):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    names = json.loads((ROOT / 'collector/data/role_names.json').read_text(encoding='utf-8'))
    manifest = {'schema_version': 1, 'source': 'image_gen',
                'asset_type': 'three production sprite atlases with profession-specific frame ornaments',
                'preparation': 'Copy original atlases; crop equal grid cells and trim transparent margins. No prop drawing or creative repainting.',
                'atlases': [], 'roles': {},
                'excluded_placeholders': ['survivor:1'],
                'placeholder_note': 'The original naming table contains survivor:1 (小矮人); user confirmed it is a placeholder, not a real role.'}
    sheets = [(Path(hunter), 'atlas_hunter_v1.png', 'hunter', 1, 12, 3),
              (Path(survivor_a), 'atlas_survivor_a_v1.png', 'survivor', 1, 13, 4),
              (Path(survivor_b), 'atlas_survivor_b_v1.png', 'survivor', 14, 13, 4)]
    for source, target, camp, start, count, rows in sheets:
        destination = output / target
        if source.resolve() != destination.resolve():
            shutil.copyfile(source, destination)
        im = Image.open(destination).convert('RGBA')
        hist = im.getchannel('A').histogram()
        if hist[0] / (im.width * im.height) < .25:
            raise ValueError('Generated atlas needs genuinely transparent gutters: ' + target)
        manifest['atlases'].append({'file': target, 'sha256': digest(destination),
                                   'size': list(im.size), 'columns': 4, 'rows': rows,
                                   'used_cells': count, 'transparent_pixel_fraction': hist[0]/(im.width*im.height)})
        for index in range(count):
            hero, col, row = start + index, index % 4, index // 4
            box = [round(col*im.width/4), round(row*im.height/rows),
                   round((col+1)*im.width/4), round((row+1)*im.height/rows)]
            cell = im.crop(box)
            bounds = cell.getchannel('A').point(lambda a: 255 if a > 12 else 0).getbbox()
            if bounds is None:
                raise ValueError('Empty role ornament cell')
            tile = cell.crop(bounds)
            file = f'{camp}_{hero}.png'
            tile.save(output / file, optimize=True)
            prefix = 'OGC2_DENFENDER_CHAR_' if camp == 'hunter' else 'OGC2_ATTACKER_CHAR_'
            key = f'{camp}:{hero}'
            if key not in ROLE_THEMES:
                continue
            job = names[prefix + 'NAME' + str(hero)]
            if ROLE_THEMES[key]['name'] != job:
                raise ValueError('Ornament role mapping differs from the game catalog')
            manifest['roles'][key] = {'file': file, 'sha256': digest(output / file),
                'name': names[prefix + 'FULLNAME' + str(hero)] + '（' + job + '）', 'profession': job,
                'motif': ROLE_THEMES[key]['motif'], 'atlas': target,
                'cell_index': index+1, 'crop_box': box, 'transparent_trim_box': list(bounds),
                'size': list(tile.size)}
    if set(manifest['roles']) != set(ROLE_THEMES):
        raise ValueError('Not all role decorations are present')
    prompts = {
        'tool': 'built-in image_gen', 'intent': 'stylized-concept, then background-extraction for hunter and survivor B',
        'shared_generation_prompt': ('Production transparent sprite atlas of richly hand-painted, dimensional vintage gothic horror game UI frame ornaments. '
            'Aged brass, weathered iron, cloth, wood, glass and gems, teal moonlit rim light and restrained warm highlights. '
            'Distinct isolated clusters of recognizable profession props and curling edge embellishments, no uniform medallions, '
            'no text, labels, grid lines, faces or card backgrounds. Four equal columns, generous transparent gutters, no cell crossing.'),
        'sheets': [{'file': name, 'rows': rows, 'columns': 4,
                    'subjects_in_row_major_order': [ROLE_THEMES.get(f'{camp}:{start+i}', {'motif':'UNUSED PLACEHOLDER; not a real role; excluded from all outputs'})['motif'] for i in range(count)],
                    'unused_cells': 'empty alpha transparency'}
                   for _, name, camp, start, count, rows in sheets],
        'critical_requests': ['Captain: recognizable wooden sailing ship AND turquoise sea waves, rope and compass.',
                              'Executioner: long crescent scythe, chain and dark cloth, not a sword.',
                              'Nurse: glass syringe, needle and rolled white gauze bandages.',
                              'Shadow claw: full black cat with pointed ears and curled tail, purple gemstones, pearls and jewelry.'],
        'user_corrected_motifs': {
            'hunter:10': '桃乐丝：兔子玩偶，移除书包与领带。',
            'hunter:12': '沈昭：刀刃、长枪与大火。',
            'survivor:3': '舞女：欧式羽毛蕾丝折扇与舞绸。',
            'survivor:7': '魔术师：高礼帽、纸牌与魔杖。',
            'survivor:9': '猎人：猎枪，移除弩箭。',
            'survivor:11': '报童：相机与报纸。',
            'survivor:12': '水鬼：鱼叉与海浪。',
        },
        'background_extraction_prompt': ('Preserve all ornament designs, colors, positions and cell layout. Remove only pale white/gray paper and backdrop haze, '
            'including between prop elements. All background and gutters must be alpha-zero, with no bright matte fringe. '
            'Keep solid painted props opaque and preserve fine antialiased fur, chains, jewelry, cloth and water details. No resizing, rearranging, additions or text.'),
    }
    (output / 'prompts.json').write_text(json.dumps(prompts, ensure_ascii=False, indent=2), encoding='utf-8')
    manifest['prompts_file'] = 'prompts.json'
    manifest['prompts_sha256'] = digest(output / 'prompts.json')
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    font = ImageFont.truetype(str(ROOT / 'collector/data/poster_fonts/NotoSansSC-VF.ttf'), 20)
    sheet = Image.new('RGB', (1080, 2250), '#11212a')
    d = ImageDraw.Draw(sheet)
    for index, (key, entry) in enumerate(manifest['roles'].items()):
        x, y = index % 4 * 270, index // 4 * 225
        tile = ImageOps.contain(Image.open(output / entry['file']).convert('RGBA'), (236, 172), Image.Resampling.LANCZOS)
        sheet.paste(tile, (x+(270-tile.width)//2, y+10+(172-tile.height)//2), tile)
        d.text((x+135, y+194), entry['name'], font=font, fill='#f1dfbf', anchor='mt')
        d.line((x+8,y+222,x+262,y+222), fill='#53635c')
    sheet.save(output / '全部角色装饰总览.jpg', quality=94)
    print(json.dumps({'output': str(output), 'roles': len(manifest['roles']), 'atlases': len(sheets)}, ensure_ascii=False))
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hunter', type=Path, required=True)
    parser.add_argument('--survivor-a', type=Path, required=True)
    parser.add_argument('--survivor-b', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    args = parser.parse_args()
    prepare(args.hunter, args.survivor_a, args.survivor_b, args.output)
