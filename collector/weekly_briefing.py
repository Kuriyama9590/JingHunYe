"""Render the weekly briefing and derive like-for-like capture changes."""
from copy import deepcopy
from decimal import Decimal
import hashlib

from PIL import Image, ImageChops, ImageDraw

from assemble_live_results import assemble
from assemble_participant_snapshot import expand
from build_daily_posters import percentage
from import_snapshot import prepare
from poster_visuals import Canvas, ROOT


def snapshot_counts(lists, details, role_names):
    source, _ = expand(assemble(lists, details, role_names), details, role_names)
    names, battles, records, _ = prepare(source)
    sides = {}
    for camp in ('hunter', 'survivor'):
        counts = {}
        for _, _, participant_camp, hero, _ in records:
            if participant_camp == camp:
                counts[hero] = counts.get(hero, 0) + 1
        total = sum(counts.values())
        ordered = sorted(counts, key=lambda hero: (-counts[hero], hero))
        rank, previous = 0, None
        roles = {}
        for position, hero in enumerate(ordered, 1):
            if counts[hero] != previous:
                rank = position
            roles[hero] = {'picks': counts[hero], 'denominator': total,
                           'rate_percent': percentage(counts[hero], total), 'rank': rank}
            previous = counts[hero]
        sides[camp] = {'denominator': total, 'roles': roles}
    return {'matches': len(battles), 'names': names, 'sides': sides}


def snapshot_comparison(sources, role_names):
    first, latest = sources[0], sources[-1]
    baseline = snapshot_counts(first[1], first[2], role_names)
    current = snapshot_counts(latest[1], latest[2], role_names)
    result = {
        'baseline_run_id': first[1]['run_id'], 'current_run_id': latest[1]['run_id'],
        'baseline_matches': baseline['matches'], 'current_matches': current['matches'],
        'rate_change_definition': '本次单批图示出场率减最早单批图示出场率，单位为百分点，保留两位小数。',
        'changes': [], 'selected_changes': [],
    }
    for camp in ('hunter', 'survivor'):
        old_side, new_side = baseline['sides'][camp], current['sides'][camp]
        changes = []
        for hero in sorted(set(old_side['roles']) | set(new_side['roles'])):
            old = old_side['roles'].get(hero, {'picks': 0, 'rate_percent': '0.00', 'rank': None})
            new = new_side['roles'].get(hero, {'picks': 0, 'rate_percent': '0.00', 'rank': None})
            item = {
                'camp': camp, 'hero_id': hero,
                'name': current['names'].get((camp, hero), baseline['names'].get((camp, hero))),
                'previous_picks': old['picks'], 'current_picks': new['picks'],
                'previous_denominator': old_side['denominator'], 'current_denominator': new_side['denominator'],
                'previous_rate_percent': old['rate_percent'], 'current_rate_percent': new['rate_percent'],
                'change_pp': str((Decimal(new['rate_percent']) - Decimal(old['rate_percent'])).quantize(Decimal('.01'))),
                'previous_rank': old['rank'], 'current_rank': new['rank'],
            }
            changes.append(item)
        changes.sort(key=lambda row: (-abs(Decimal(row['change_pp'])), row['hero_id']))
        result['changes'].extend(changes)
        result['selected_changes'].append(changes[0])
    return result


def prepare_briefing(sources, role_names, supplied):
    if not isinstance(supplied, dict):
        raise ValueError('Supply the reviewed weekly briefing JSON with game update information')
    briefing = deepcopy(supplied)
    comparison = snapshot_comparison(sources, role_names)
    first, latest = comparison['baseline_run_id'][:8], comparison['current_run_id'][:8]
    lines = [f"有效对局 {comparison['baseline_matches']:,} → {comparison['current_matches']:,} 场"]
    for change in comparison['selected_changes']:
        camp = '追捕' if change['camp'] == 'hunter' else '逃生'
        name = change['name'].split('（', 1)[0]
        value = Decimal(change['change_pp'])
        lines.append(f"{camp} · {name} {'+' if value > 0 else ''}{value:.2f}个百分点")
    briefing['data_changes'] = {
        'subtitle': f'{first[4:6]}.{first[6:8]} → {latest[4:6]}.{latest[6:8]} 采集快照对比',
        'lines': lines,
        'source_label': '分别采用两批有效样本，展示各阵营出场率变动最大的角色。',
    }
    briefing['data_comparison'] = comparison
    briefing.setdefault('personal', {'lines': ['日报调整为周报', '积累更多样本，减轻更新压力']})
    for key in ('data_changes', 'game_updates', 'personal'):
        section = briefing.get(key)
        if (not isinstance(section, dict) or not isinstance(section.get('lines'), list) or
                not section['lines'] or any(not isinstance(line, str) or not line.strip() for line in section['lines'])):
            raise ValueError('Weekly briefing section requires reviewed text lines: ' + key)
    return briefing


def wrapped_lines(c, lines, width, size):
    """Wrap supplied text without altering its content."""
    result = []
    font = c.font(size)
    for line in lines:
        for paragraph in line.splitlines():
            current = ''
            for character in paragraph:
                if current and c.draw.textlength(current + character, font=font) > width:
                    result.append(current)
                    current = character
                else:
                    current += character
            if current:
                result.append(current)
    return result


def place_visual(c, specification, box):
    path = (ROOT / specification['file']).resolve()
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != specification['sha256']:
        raise ValueError('Weekly briefing visual checksum differs: ' + str(path))
    visual = Image.open(path).convert('RGBA')
    crop = specification.get('crop')
    if crop:
        if (len(crop) != 4 or not 0 <= crop[0] < crop[2] <= visual.width or
                not 0 <= crop[1] < crop[3] <= visual.height):
            raise ValueError('Weekly briefing visual crop is outside its original image')
        visual = visual.crop(crop)
    if specification.get('shape') == 'circle':
        mask = Image.new('L', visual.size)
        ImageDraw.Draw(mask).ellipse((0, 0, visual.width - 1, visual.height - 1), fill=255)
        visual.putalpha(ImageChops.multiply(visual.getchannel('A'), mask))
    bounds = c.art(visual, box, trim=True)
    return {'file': specification['file'], 'sha256': specification['sha256'],
            'crop': crop, 'shape': specification.get('shape'), 'box': list(bounds)}


def render_briefing(summary, font_path, bold_path, art):
    c = Canvas(font_path, bold_path)
    c.text(76, 145, '逃出惊魂夜 · 每周简报', 27, '#80e4c4', face='display')
    c.text(889, 145, summary['snapshot_date'].replace('-', '.'), 25, c.muted, True, 'rt')
    c.headline(74, 207, '本周信息速览', 75)
    # A translucent reading area keeps the original architecture visible while
    # giving the three illustrated sections one continuous editorial surface.
    shade = Image.new('RGBA', c.image.size)
    shade_draw = ImageDraw.Draw(shade)
    for y in range(307, 1176):
        edge = min(1, (y - 307) / 35, (1176 - y) / 35)
        shade_draw.line((69, y, 896, y), fill=(8, 22, 28, round(202 * edge)))
    c.image.paste(shade, (0, 0), shade)
    c.draw = ImageDraw.Draw(c.image)
    briefing = summary['briefing']
    data = briefing['data_changes']
    c.text(79, 319, '本周数据主要变化', 31, '#ffb778', True, face='display')
    c.text(80, 363, data['subtitle'], 23, c.muted)
    sample_box = c.text(889, 363, data['lines'][0], 22, c.muted, anchor='rt')
    role_checks = []
    for index, change in enumerate(briefing['data_comparison']['selected_changes']):
        x = 79 + index * 414
        camp, hero = change['camp'], change['hero_id']
        accent = '#80e4c4' if Decimal(change['change_pp']) >= 0 else '#f09183'
        portrait = c.art(art[f'{camp}:{hero}']['icon'], (x, 407, 127, 146), trim=True)
        camp_label = '追捕' if camp == 'hunter' else '逃生'
        name = change['name'].split('（', 1)[0]
        c.text(x + 145, 407, camp_label + ' · ' + name, 28, c.ink, True, max_width=249)
        value = Decimal(change['change_pp'])
        arrow = '↑' if value > 0 else '↓' if value < 0 else '—'
        change_text = f'{arrow} {abs(value):.2f}'
        change_box = c.text(x + 140, 446, change_text, 59, accent, True, max_width=253)
        c.text(x + 145, 511, '个百分点', 20, c.muted)
        rates = change['previous_rate_percent'] + '%  →  ' + change['current_rate_percent'] + '%'
        c.text(x + 145, 541, rates, 23, c.ink)
        maximum = max(Decimal(change['previous_rate_percent']), Decimal(change['current_rate_percent']))
        lengths = [round(float(Decimal(change[key]) / maximum) * 225) if maximum else 0
                   for key in ('previous_rate_percent', 'current_rate_percent')]
        for bar_index, (length, color) in enumerate(zip(lengths, ('#637c7b', accent))):
            y = 577 + bar_index * 13
            c.draw.rounded_rectangle((x + 145, y, x + 370, y + 5), radius=2, fill='#243e43')
            if length:
                c.draw.rounded_rectangle((x + 145, y, x + 145 + length, y + 5), radius=2, fill=color)
        role_checks.append({
            'camp': camp, 'hero_id': hero, 'name': name, 'change_pp': change['change_pp'],
            'direction': arrow, 'displayed_change': change_text,
            'previous_rate_percent': change['previous_rate_percent'],
            'current_rate_percent': change['current_rate_percent'],
            'portrait_box': list(portrait), 'change_box': list(change_box),
            'bar_lengths': lengths, 'bar_max_width': 225,
        })
    c.draw.line((79, 620, 890, 620), fill='#58716c', width=1)

    updates = briefing['game_updates']
    c.text(79, 646, '游戏更新信息', 28, '#80e4c4', face='display')
    c.headline(77, 690, updates['headline'], 51, width=466)
    date_box = c.text(79, 762, updates['release_date_label'], 88, '#f3ddad', True)
    c.text(date_box[2] + 16, 813, updates['release_status_label'], 29, c.ink)
    c.text(81, 866, updates['detail'], 28, c.ink, max_width=470)
    c.text(81, 913, updates['source_label'], 21, c.muted, max_width=480)
    update_asset = place_visual(c, updates['visual'], (574, 654, 310, 270))
    c.text(729, 938, updates['visual']['caption'], 20, c.muted, anchor='mt')
    c.draw.line((79, 965, 890, 965), fill='#58716c', width=1)

    personal = briefing['personal']
    c.text(79, 986, '我的一些信息', 28, '#e9dbc1', face='display')
    personal_lines = wrapped_lines(c, personal['lines'], 493, 32)
    if len(personal_lines) > 3:
        raise ValueError('Personal weekly note exceeds three readable lines')
    for index, line in enumerate(personal_lines):
        c.text(80, 1033 + index * 42, line, 32, c.ink, True, max_width=493)
    personal_asset = place_visual(c, personal['visual'], (607, 981, 279, 189))
    checks = [
        {'section': 'data_changes', 'layout_version': 'illustrated-editorial-v2',
         'subtitle': data['subtitle'], 'sample_text': data['lines'][0],
         'sample_box': list(sample_box), 'role_checks': role_checks},
        {'section': 'game_updates', 'layout_version': 'illustrated-editorial-v2',
         'rendered_fragments': [updates['headline'], updates['release_date_label'],
                                updates['release_status_label'], updates['detail'], updates['source_label'],
                                updates['visual']['caption']],
         'asset_checks': [update_asset]},
        {'section': 'personal', 'layout_version': 'illustrated-editorial-v2',
         'rendered_lines': personal_lines, 'asset_checks': [personal_asset]},
    ]
    c.footer(summary, 2, '#80e4c4', page_is_absolute=True)
    c.image.info['briefing_checks'] = checks
    return c.image
