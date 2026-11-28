"""Independently reconcile public rank replies, raw matches and delivered posters."""
import argparse
import collections
import hashlib
import json
import math
from decimal import Decimal, ROUND_HALF_UP
from datetime import date
from functools import cmp_to_key
from fractions import Fraction
from pathlib import Path

from PIL import Image
from daily_roster_audit import audit_roster

ROOT = Path(__file__).resolve().parent.parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def verify_metric_group(group,camp,fields,sample_counts,totals,names,minimum_observed_picks=1):
    """Verify raw sums and exact per-pick ranks for one camp independently."""
    label=camp.capitalize()
    require(group['sample_picks']==sum(sample_counts.values()),label+' metric sample differs')
    require(set(group['metrics'])==set(fields),'Missing or unexpected '+camp+' metric')
    leaders,role_rows={},0

    def rounded(total,count):
        return str((Decimal(total)/Decimal(count)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))

    def compare(left,right):
        left_eligible = left['observed_picks'] >= minimum_observed_picks
        right_eligible = right['observed_picks'] >= minimum_observed_picks
        if left_eligible != right_eligible:
            return -1 if left_eligible else 1
        if left_eligible:
            delta=left['total']*right['observed_picks']-right['total']*left['observed_picks']
            if delta: return -1 if delta>0 else 1
        return (left['hero_id']>right['hero_id'])-(left['hero_id']<right['hero_id'])

    for key,(field,unit,confirmed) in fields.items():
        metric=group['metrics'][key]
        require(metric['source_field']==field and metric['unit']==unit and metric['unit_confirmed'] is confirmed,
                label+' metric field or unit differs')
        rows=[]
        for hero,picks in sample_counts.items():
            tally=totals[key][hero]; observed=tally['observed_picks']
            rows.append({'hero_id':hero,'name':names[camp,hero],'sample_picks':picks,
                'observed_picks':observed,'missing_picks':tally['missing_picks'],'null_picks':tally['null_picks'],
                'unavailable_picks':tally['missing_picks']+tally['null_picks'],
                'total':tally['total'] if observed else None,
                'average':rounded(tally['total'],observed) if observed else None})
            require(observed+tally['missing_picks']+tally['null_picks']==picks,
                    'Metric missingness does not partition the role sample')
        rows.sort(key=cmp_to_key(compare))
        previous,rank=None,None
        for position,row in enumerate(rows,1):
            if row['observed_picks'] < minimum_observed_picks:
                row['rank']=None
                continue
            if previous is None or row['total']*previous['observed_picks']!=previous['total']*row['observed_picks']:
                rank=position
            row['rank']=rank; previous=row
        require(metric['roles']==rows,label+' means, missingness or exact ranks differ: '+key)
        champions=[row for row in rows if row['rank']==1]
        require(metric['leaders']==champions and metric['leader']==(champions[0] if champions else None),
                label+' metric leader selection differs: '+key)
        aggregate={name:sum(row[name] for row in rows) for name in
                   ('sample_picks','observed_picks','missing_picks','null_picks','unavailable_picks')}
        aggregate['total']=sum(row['total'] for row in rows if row['total'] is not None) if aggregate['observed_picks'] else None
        aggregate['average']=rounded(aggregate['total'],aggregate['observed_picks']) if aggregate['observed_picks'] else None
        for name,expected in aggregate.items():
            require(metric[name]==expected,label+' metric aggregate differs: '+key+'.'+name)
        leaders[key]=[{name:row[name] for name in ('hero_id','name','average','observed_picks')} for row in champions]
        role_rows+=len(rows)
    return leaders,role_rows


def verify_supplemental(directory, details, summary, valid_bids):
    """Recount pairs from compact rows and metrics directly from indexed JSONL.

    This verifier deliberately does not import the supplemental builder or its
    aggregation helpers. Exact means are compared by cross multiplication.
    """
    data = summary['supplemental_statistics']
    semantics=data.get('metric_semantics_version')
    require(data.get('schema_version') == 1 and semantics in
            ('full-response-per-pick-v1','full-response-per-pick-v2','full-response-per-pick-v3'),
            'Unsupported supplemental metric semantics')
    require(data['run_id'] == details['run_id'] == summary['run_id'], 'Mixed supplemental run')
    require(data['match_count'] == len(valid_bids) == summary['match_count'] and
            data['participant_picks'] == len(valid_bids) * 10 == summary['participant_picks'],
            'Supplemental effective sample differs')
    names = {(camp, role['hero_id']): role['name']
             for camp, side in summary['sides'].items() for role in side['roles']}
    pair_counts, survivor_picks, hunter_picks = collections.Counter(), collections.Counter(), collections.Counter()
    effective_people = {}
    for bid in valid_bids:
        people = details['battles'][bid]['player_info']
        hunters = []
        for avatar, person in people.items():
            extra = person['match_extra_info']
            effective_people[bid, avatar] = (extra['is_escaper'], extra['hero_id'])
            if extra['is_escaper'] == 0:
                hunters.append(extra['hero_id'])
                hunter_picks[extra['hero_id']]+=1
            else:
                survivor_picks[extra['hero_id']] += 1
        require(len(hunters) == 2, 'Supplemental match has no hunter pair')
        pair_counts[tuple(sorted(hunters))] += 1

    def rounded(total, denominator, scale=1):
        return str((Decimal(total) * scale / Decimal(denominator)).quantize(
            Decimal('.01'), rounding=ROUND_HALF_UP))

    expected_pairs = []
    last_count, rank = None, 0
    for index, (heroes, count) in enumerate(sorted(pair_counts.items(), key=lambda row: (-row[1], row[0])), 1):
        if count != last_count:
            rank = index
        expected_pairs.append({'hero_ids': list(heroes), 'names': [names['hunter', h] for h in heroes],
                               'rank': rank, 'matches': count,
                               'match_rate_percent': rounded(count, len(valid_bids), 100)})
        last_count = count
    pairs = data['hunter_pairs']
    require(pairs['sample_matches'] == len(valid_bids), 'Hunter pair denominator differs')
    require(pairs['pairs'] == expected_pairs, 'Hunter pair frequencies or exact ranks differ')
    require(pairs['top_three'] == expected_pairs[:3], 'Hunter top-three selection differs')

    # These definitions are independently pinned to the raw public schema.
    fields = {'charge': ('decryption_progress', '进度点/人次', True),
              'kite': ('duration_restraint', '原始值/人次', False),
              'rescue': ('rescue_count', '次/人次', True),
              'control': ('control_hunter_records' if semantics=='full-response-per-pick-v1' else
                          'add_stun_count', '次/人次', True)}
    hunter_fields={'hit':('hit_count','次/人次',True),'knockdown':('knockdown_count','次/人次',True)}
    if semantics!='full-response-per-pick-v3': hunter_fields={}
    definitions={'survivor':fields,'hunter':hunter_fields}
    samples={'survivor':survivor_picks,'hunter':hunter_picks}
    totals={camp:{key:{hero:collections.Counter() for hero in samples[camp]} for key in defs}
            for camp,defs in definitions.items()}
    archive_path = Path(directory) / 'rank_battles_full.jsonl'
    expected_index = details.get('full_response_index', {})
    require(set(expected_index) == set(details['battles']), 'Incomplete supplemental archive index')
    require(set(valid_bids).issubset(expected_index), 'An effective match has no archive record')
    seen, included = set(), set()
    record_count, player_records = 0, 0
    archive_hash = hashlib.sha256()
    with archive_path.open('rb') as stream:
        for number, line in enumerate(stream, 1):
            archive_hash.update(line)
            record_count += 1
            record = json.loads(line)
            bid = record.get('battle_id')
            require(record.get('run_id') == details['run_id'] and bid in expected_index,
                    'Unexpected supplemental archive identity')
            entry = expected_index[bid]
            if entry['record_index'] != number:
                continue  # Earlier replies are retained; only the indexed reply contributes.
            require(hashlib.sha256(line).hexdigest() == entry['line_sha256'],
                    'Supplemental indexed record checksum differs')
            require(bid not in seen, 'Repeated indexed supplemental match')
            seen.add(bid)
            battle = record['battle']
            require(battle.get('battle_id') == bid, 'Supplemental raw match identity differs')
            people = battle.get('player_info', {})
            player_records += len(people)
            if bid not in valid_bids:
                continue
            require(set(people) == set(details['battles'][bid]['player_info']),
                    'Supplemental raw participant set differs')
            for avatar, person in people.items():
                extra = person['match_extra_info']
                require((extra.get('is_escaper'), extra.get('hero_id')) == effective_people[bid, avatar]
                        and person.get('avatar_id') == avatar and extra.get('g_avatar_id') == avatar
                        and type(extra.get('is_ai')) is int and extra['is_ai'] == 0,
                        'Supplemental raw participant, hero or camp differs')
                saved_extra = details['battles'][bid]['player_info'][avatar]['match_extra_info']
                require(all(extra.get(field) == saved_extra.get(field) for field in ('is_win', 'is_tie')),
                        'Supplemental raw outcome differs')
                included.add((bid, avatar))
                camp='survivor' if extra['is_escaper']==1 else 'hunter'
                hero = extra['hero_id']
                for key, (field, _, _) in definitions[camp].items():
                    tally = totals[camp][key][hero]
                    if field not in extra:
                        tally['missing_picks'] += 1
                    elif extra[field] is None:
                        tally['null_picks'] += 1
                    else:
                        value = extra[field]
                        if key == 'control' and semantics=='full-response-per-pick-v1':
                            require(isinstance(value, list), 'Control events are not a list')
                            for event in value:
                                require(isinstance(event, dict) and isinstance(event.get('avatar_id'), str)
                                        and bool(event['avatar_id']), 'Control event identity is invalid')
                                stamp = event.get('time')
                                require(type(stamp) in (int, float) and math.isfinite(stamp) and stamp >= 0,
                                        'Control event occurrence time is invalid')
                            value = len(value)
                        else:
                            require(type(value) is int and value >= 0, 'Noninteger or negative raw metric')
                        tally['total'] += value
                        tally['observed_picks'] += 1
    require(seen == set(expected_index) and record_count == details['full_response_storage']['records'],
            'Supplemental archive coverage differs')
    require(included == set(effective_people), 'Supplemental effective participant coverage differs')
    provenance = data['archive_provenance']
    for key, expected in {
        'file': archive_path.name, 'sha256': archive_hash.hexdigest(),
        'source_file': '全员发布原始汇总.json', 'source_sha256': summary['source_sha256'],
        'index_file': 'rank_battles.json',
        'index_sha256': hashlib.sha256((Path(directory) / 'rank_battles.json').read_bytes()).hexdigest(),
        'records_retained': record_count, 'unique_battles': len(seen), 'player_records': player_records,
        'indexed_lines_verified': len(seen), 'effective_records_verified': len(included),
    }.items():
        require(provenance.get(key) == expected, 'Supplemental provenance differs: ' + key)
    require(summary['full_response_archive']['sha256'] == archive_hash.hexdigest(),
            'Supplemental full archive checksum differs')

    leaders,role_rows=verify_metric_group(data['survivor_metrics'],'survivor',fields,
                                         survivor_picks,totals['survivor'],names)
    hunter_leaders,hunter_rows={},0
    if semantics=='full-response-per-pick-v3':
        require('hunter_metrics' in data,'V3 supplemental report is missing hunter metrics')
        hunter_leaders,hunter_rows=verify_metric_group(data['hunter_metrics'],'hunter',hunter_fields,
                                                      hunter_picks,totals['hunter'],names)
    else:
        require('hunter_metrics' not in data,'Legacy supplemental semantics unexpectedly contain hunter metrics')
    return {'passed':True,'metric_semantics_version':semantics,
            'valid_matches':len(valid_bids),'hunter_pair_types':len(expected_pairs),
            'hunter_top_three':expected_pairs[:3],'survivor_picks':sum(survivor_picks.values()),
            'metric_role_rows_checked':role_rows,'survivor_leaders':leaders,
            'hunter_picks':sum(hunter_picks.values()),'hunter_metric_role_rows_checked':hunter_rows,
            'hunter_leaders':hunter_leaders,
            'indexed_lines_verified':len(seen),'effective_records_verified':len(included),
            'method':'Independent compact pair count and indexed raw-field sums; exact-ratio ranks'}


def verify_cover_collage(summary,info,settings):
    """Check that an unframed cover includes exactly the effective role roster."""
    issue=summary.get('issue_number')
    require(summary.get('cover_layout')=='unframed_character_collage_v1' and type(issue) is int and issue>0,
            'Character-collage cover layout or issue number differs')
    require(settings.get('issue_number')==issue and settings.get('cover_layout')==summary['cover_layout'] and
            summary.get('issue_label')==(settings.get('issue_label') or f'第{issue}期'),
            'Cover issue number, label or layout disagrees with saved image settings')
    require(info.get('role_frame_checks',[])==[], 'Collage cover must not have character frames')
    expected={(camp,role['hero_id']) for camp,side in summary['sides'].items() for role in side['roles']}
    checks=info.get('cover_character_checks',[])
    actual=[(item['camp'],item['hero_id']) for item in checks]
    require(len(actual)==len(expected) and set(actual)==expected,
            'Cover character roster has missing, repeated or invented roles')
    for item in checks:
        box=item['box']
        require(len(box)==4 and all(type(value) in (int,float) and math.isfinite(value) for value in box)
                and 0<=box[0]<box[2]<=1080 and 0<=box[1]<box[3]<=1440,
                'A cover character is cropped outside the image')
    return len(checks)


def verify_cover_hero(summary,info,settings):
    """Verify a generated overall hero composition and its original references.

    Reference identities describe the source artwork, not pixel-level avatar
    boxes in the generated poster. The output keeps the approved 3:4 format.
    """
    issue=summary.get('issue_number')
    require(summary.get('cover_layout')=='douyin_hero_v1' and type(issue) is int and issue>0,
            'Hero-cover layout or issue number differs')
    require(settings.get('cover_layout')==summary['cover_layout'] and settings.get('issue_number')==issue
            and summary.get('issue_label')==(settings.get('issue_label') or f'第{issue}期')
            and settings.get('snapshot_date',summary['snapshot_date'])==summary['snapshot_date'],
            'Hero-cover issue, date or layout disagrees with saved settings')
    require(info.get('role_frame_checks',[])==[], 'Hero cover must not have character frames')
    require(tuple(info['size'])==(1080,1440),'Hero cover must keep the approved 3:4 size')
    provenance=summary['cover_art']
    asset_dir=ROOT/'collector/data/cover_assets'
    manifest_path=(ROOT/provenance['manifest']).resolve()
    require(manifest_path==asset_dir.resolve()/'manifest.json','Invalid hero-cover manifest path')
    payload=manifest_path.read_bytes()
    require(hashlib.sha256(payload).hexdigest()==provenance['manifest_sha256'],
            'Hero-cover manifest checksum differs')
    manifest=json.loads(payload)
    require(manifest.get('source')=='image_gen','Hero-cover art source differs')
    expected={'hunter:8','hunter:9','hunter:7','survivor:20','survivor:16','survivor:5'}
    keys=manifest['reference_keys']
    require(len(keys)==len(expected) and set(keys)==expected,
            'Hero-cover reference character roster differs')
    supplied=info.get('cover_character_checks',[])
    if supplied:
        supplied_keys=[f"{row['camp']}:{row['hero_id']}" for row in supplied]
        require(len(supplied_keys)==len(expected) and set(supplied_keys)==expected,
                'Hero-cover reference metadata differs')
    filename=manifest['file']
    require(isinstance(filename,str) and Path(filename).name==filename and filename not in ('.','..'),
            'Invalid hero-cover artwork filename')
    artwork=asset_dir/filename
    require(hashlib.sha256(artwork.read_bytes()).hexdigest()==manifest['sha256'],
            'Hero-cover artwork checksum differs')
    with Image.open(artwork) as image:
        require(image.format=='PNG' and min(image.size)>0,'Hero-cover master is not a valid PNG')
        image.verify()
    originals=read(ROOT/'collector/data/poster_assets/avatars.json')
    reference_sources=manifest['reference_sources']
    require(len(reference_sources)==len(expected) and {item['key'] for item in reference_sources}==expected,
            'Hero-cover original reference provenance is incomplete')
    for entry in reference_sources:
        role=originals['roles'][entry['key']]
        path=(ROOT/entry['file']).resolve()
        allowed={(ROOT/'collector/data/poster_assets'/role[field]).resolve()
                 for field in ('icon','card') if field in role}
        require(path in allowed,'Hero-cover reference points to a different original portrait')
        filename=path.name
        catalog_file=next((record for record in originals['files'].values() if record['file']==filename),None)
        require(catalog_file is not None,'Original hero reference is not catalogued')
        require(entry['sha256']==catalog_file['png_sha256']==hashlib.sha256(path.read_bytes()).hexdigest(),
                'Hero-cover original reference portrait checksum differs')
    return {'passed':True,'source':'image_gen','layout':'douyin_hero_v1',
            'reference_keys':keys,'original_reference_pngs_checked':len(reference_sources),
            'master_sha256':manifest['sha256'],'manifest_sha256':provenance['manifest_sha256'],
            'output_size':[1080,1440]}


def verify_role_frames(summary,directory):
    """Bind profession decoration metadata to the actual roles on each card."""
    new_performance_layout=summary.get('template_version',0)>=8
    if new_performance_layout:
        settings_path=Path(directory)/'图片生成设置.json'
        settings=read(settings_path) if settings_path.exists() else {}
        legacy_comments={
            'hunter':'你礼爷爷依旧五级大轰炸',
            'survivor':'聆听，囚徒惨叫的哀嚎！'}
        comments=settings.get('performance_comments',
            legacy_comments if summary.get('run_id')=='20261110_093227' else {'hunter':'','survivor':''})
        require(isinstance(comments,dict) and set(comments)=={'hunter','survivor'} and
                all(isinstance(value,str) for value in comments.values()),
                'Performance commentary settings must contain two strings, including blanks')
        require(summary.get('performance_comments')==comments,
                'Performance commentary differs from the saved issue settings')
        require(summary['images'][4].get('performance_comment')==comments['survivor'] and
                summary['images'][5].get('performance_comment')==comments['hunter'],
                'Performance image commentary is missing or assigned to the wrong camp')
    decor = summary.get('role_frame_decoration', {})
    module = ROOT / 'collector/role_frame_decor.py'
    require(decor.get('file') == 'collector/role_frame_decor.py' and
            decor.get('sha256') == hashlib.sha256(module.read_bytes()).hexdigest(),
            'Role-frame decoration source differs')
    require(decor.get('source') == 'image_gen', 'Role-frame artwork was not recorded as Image Gen')
    themes = decor.get('themes', {})
    require(set(themes) == {f'{camp}:{hero}' for camp, heroes in
                            [('hunter',range(1,13)),('survivor',range(2,27))]
                            for hero in heroes}, 'Profession decoration coverage is incomplete')
    role_names = read(ROOT / 'collector/data/role_names.json')
    for key, theme in themes.items():
        camp, hero = key.split(':')
        prefix = 'OGC2_DENFENDER_CHAR_NAME' if camp == 'hunter' else 'OGC2_ATTACKER_CHAR_NAME'
        require(theme['name'] == role_names[prefix + hero] and bool(theme['motif']),
                'Profession decoration name or motif differs')
    asset_dir=ROOT/'collector/data/role_frame_assets'
    asset_manifest_path=asset_dir/'manifest.json'
    asset_payload=asset_manifest_path.read_bytes()
    assets=json.loads(asset_payload)
    require(assets.get('source')=='image_gen' and set(themes)==set(assets.get('roles',{})),
            'AI profession asset coverage or source differs')
    asset_names=set()
    for key in themes:
        entry=assets['roles'][key]
        filename=entry['file']
        require(isinstance(filename,str) and Path(filename).name==filename and filename not in ('.','..'),
                'Invalid AI profession asset filename')
        path=asset_dir/filename
        require(filename not in asset_names and hashlib.sha256(path.read_bytes()).hexdigest()==entry['sha256'],
                'AI profession asset is reused or its checksum differs')
        camp,hero=key.split(':')
        prefix='OGC2_DENFENDER_CHAR_' if camp=='hunter' else 'OGC2_ATTACKER_CHAR_'
        expected_name=role_names[prefix+'FULLNAME'+hero]+'（'+role_names[prefix+'NAME'+hero]+'）'
        require(entry.get('profession')==themes[key]['name'] and entry.get('name')==expected_name,
                'AI profession asset person or profession name differs')
        asset_names.add(filename)
        with Image.open(path) as image:
            require(image.format=='PNG' and image.mode=='RGBA' and image.getchannel('A').getbbox() is not None,
                    'AI profession asset is not a nonempty transparent PNG')
    for camp, side in summary['sides'].items():
        require(all(f"{camp}:{r['hero_id']}" in themes for r in side['roles']),
                'An effective role has no profession decoration')
    images = summary['images']
    checked = 0

    def check_frames(info, expected):
        nonlocal checked
        actual = info.get('role_frame_checks', [])
        require(actual == expected, 'Profession frame role, box or compact mode differs: ' + info['name'])
        checked += len(actual)

    cover_characters=0
    cover_art_check=None
    if summary.get('cover_layout')=='douyin_hero_v1':
        settings=read(Path(directory)/'图片生成设置.json')
        cover_art_check=verify_cover_hero(summary,images[0],settings)
    elif summary.get('cover_layout')=='unframed_character_collage_v1':
        settings=read(Path(directory)/'图片生成设置.json')
        cover_characters=verify_cover_collage(summary,images[0],settings)
    else:
        cover = []
        for camp, top, height in [('hunter',635,166),('survivor',905,155)]:
            for index, role in enumerate(summary['sides'][camp]['roles'][:3]):
                x = 77 + index * 271
                cover.append({'camp':camp,'hero_ids':[role['hero_id']],
                              'box':[x,top,x+252,top+height],'compact':False})
        check_frames(images[0], cover)
    for index,camp in [(1,'hunter'),(2,'survivor')]:
        info, roles = images[index], summary['sides'][camp]['roles']
        frames, avatars = info.get('role_frame_checks',[]), info.get('avatar_scale_checks',[])
        require(len(frames) == len(roles) == len(avatars), 'Main role-frame row coverage differs')
        for frame,role,avatar in zip(frames,roles,avatars):
            require(frame['camp'] == camp and frame['hero_ids'] == [role['hero_id']]
                    and frame['compact'] is True, 'Main role-frame identity differs')
            box,portrait = frame['box'],avatar['avatar_box']
            require(box[0] == 78 and box[2] == 887 and box[1]-2 <= portrait[1] < portrait[3] <= box[3]+2,
                    'Main role-frame box disagrees with its portrait row')
            checked += 1
    supplemental = summary['supplemental_statistics']
    expected = []
    for index,pair in enumerate(supplemental['hunter_pairs']['top_three']):
        y = 349 + index*244
        expected.append({'camp':'hunter','hero_ids':pair['hero_ids'],
                         'box':[74,y,892,y+221],'compact':False})
    check_frames(images[3], expected)
    expected = []
    survivor_gap,survivor_height=(355,330) if new_performance_layout else (370,345)
    for index,key in enumerate(('charge','kite','rescue','control')):
        leader = supplemental['survivor_metrics']['metrics'][key]['leader']
        x,y = 74+index%2*418,349+index//2*survivor_gap
        expected.append({'camp':'survivor','hero_ids':[leader['hero_id']],
                         'box':[x,y,x+398,y+survivor_height],'compact':False})
    check_frames(images[4], expected)
    has_hunter_metrics='hunter_metrics' in supplemental
    if has_hunter_metrics:
        expected=[]
        for index,key in enumerate(('hit','knockdown')):
            leader=supplemental['hunter_metrics']['metrics'][key]['leader']
            x=74+index*418
            expected.append({'camp':'hunter','hero_ids':[leader['hero_id']],
                             'box':[x,349,x+398,1032],'compact':False})
        check_frames(images[5],expected)
    if 'player_preferences' in summary:
        offset=1 if has_hunter_metrics else 0
        for index,camp in [(5+offset,'hunter'),(6+offset,'survivor')]:
            info=images[index]
            preference_roles=summary['player_preferences'][camp]['roles']
            visible=[r for r in preference_roles if r['exact_votes']['numerator']>0]
            zeros=[r for r in preference_roles if r['exact_votes']['numerator']==0]
            require(info.get('preferences_visible_roles')==[r['hero_id'] for r in visible] and
                    info.get('preferences_zero_vote_roles')==[r['hero_id'] for r in zeros],
                    'Preference visible or zero-vote role metadata differs')
            require(visible and len(info.get('avatar_scale_checks',[]))==len(visible),
                    'Preference portrait row coverage differs')
            if summary.get('preference_layout_version',1)>=2:
                title='榜前追捕常用角色' if camp=='hunter' else '榜前逃生常用角色'
                comparison=summary['player_preferences'].get('comparison',{})
                require(info.get('preference_title')==title and
                        info.get('preference_comparison_label')==
                        comparison.get('label','暂无上期对比'),
                        'Preference title or comparison label differs')
                header=info.get('preference_header_checks',{})
                require(header and header['comparison_box'][0]-header['subtitle_box'][2]>=24,
                        'Preference comparison label is too close to its subtitle')
                for check in info['avatar_scale_checks']:
                    fields=('name_box','vote_box','rate_box','rank_change_box','rate_change_box')
                    boxes=[check[field] for field in fields]
                    require(all(right[0]-left[2]>=10 for left,right in zip(boxes,boxes[1:])),
                            'Preference table text columns are too close')
                    require(all(64<=box[0]<=box[2]<=900 and 140<=box[1]<=box[3]<=1216 for box in boxes),
                            'Preference table text lies outside the safe area')
            expected=[]
            height=568/len(visible)
            for position,role in enumerate(visible):
                top=536+position*height
                expected.append({'camp':camp,'hero_ids':[role['hero_id']],
                                 'box':[80,top+1,886,top+height-1],'compact':True})
            check_frames(info,expected)
    return {'passed':True,'profession_themes':len(themes),'frame_boxes_checked':checked,
            'cover_characters_checked':cover_characters,
            'cover_art_check':cover_art_check,
            'ai_assets_checked':len(asset_names),
            'asset_manifest_sha256':hashlib.sha256(asset_payload).hexdigest()}


def verify_preference_comparison(summary):
    """Check dated preference deltas directly against the archived vote table."""
    data = summary['player_preferences']
    comparison = data.get('comparison', {})
    fields = ('change_status', 'previous_rank', 'previous_vote_rate_percent', 'rank_change', 'rate_change_pp')
    if not comparison.get('available'):
        require(not any(key in role for camp in ('hunter', 'survivor') for role in data[camp]['roles']
                        for key in fields), 'Preference changes have no comparison baseline')
        return {'available': False, 'roles_checked': 0}
    path = (ROOT / comparison['file']).resolve()
    require(path.is_relative_to(ROOT.resolve()), 'Preference comparison reference is outside the project')
    payload = path.read_bytes()
    require(hashlib.sha256(payload).hexdigest() == comparison['sha256'],
            'Preference comparison baseline checksum differs')
    baseline = json.loads(payload)
    previous = baseline['player_preferences']
    gap = (date.fromisoformat(summary['snapshot_date']) - date.fromisoformat(baseline['snapshot_date'])).days
    require(gap > 0 and comparison['snapshot_date'] == baseline['snapshot_date'] == previous['snapshot_date'] and
            comparison['calendar_gap_days'] == gap and comparison['label'] ==
            ('较昨日' if gap == 1 else '较上期') + date.fromisoformat(baseline['snapshot_date']).strftime('%m.%d'),
            'Preference comparison date or label differs')
    require(baseline['top_each'] == summary['top_each'] and baseline['policy_version'] == summary['policy_version'] and
            all(previous[key] == data[key] for key in ('semantics_version', 'minimum_matches')),
            'Preference comparison semantics differ')
    checked = 0
    for camp in ('hunter', 'survivor'):
        side = previous[camp]
        rows, eligible = side['roles'], side['eligible_players']
        require(type(eligible) is int and eligible >= 0 and rows and
                side['board_players'] == baseline['top_each'] and
                len({row['hero_id'] for row in rows}) == len(rows),
                'Preference comparison roster is incomplete')
        votes = {}
        for row in rows:
            exact = row['exact_votes']
            require(type(row['hero_id']) is int and row['hero_id'] > 0 and
                    type(exact['numerator']) is int and exact['numerator'] >= 0 and
                    type(exact['denominator']) is int and exact['denominator'] > 0,
                    'Preference comparison exact votes are invalid')
            votes[row['hero_id']] = Fraction(exact['numerator'], exact['denominator'])
        require(sum(votes.values(), Fraction(0)) == eligible,
                'Preference comparison votes do not match eligible players')
        last_vote, rank = None, None
        for position, row in enumerate(sorted(rows, key=lambda role: (-votes[role['hero_id']], role['hero_id'])), 1):
            vote = votes[row['hero_id']]
            if vote != last_vote:
                rank = position
            last_vote = vote
            rate = str((Decimal(vote.numerator) * 100 / Decimal(vote.denominator) / eligible).quantize(
                Decimal('.01'), rounding=ROUND_HALF_UP)) if eligible else None
            require(row['rank'] == (rank if eligible else None) and row['vote_rate_percent'] == rate,
                    'Preference comparison archived rank or vote rate differs')
        old_roles = {row['hero_id']: row for row in rows}
        for role in data[camp]['roles']:
            old = old_roles.get(role['hero_id'])
            if old is None or old['rank'] is None or role['rank'] is None:
                expected = {'change_status': 'new' if old is None else 'unavailable',
                            'previous_rank': None, 'previous_vote_rate_percent': None,
                            'rank_change': None, 'rate_change_pp': None}
            else:
                expected = {'change_status': 'compared', 'previous_rank': old['rank'],
                            'previous_vote_rate_percent': old['vote_rate_percent'],
                            'rank_change': old['rank'] - role['rank'],
                            'rate_change_pp': str((Decimal(role['vote_rate_percent']) -
                                                   Decimal(old['vote_rate_percent'])).quantize(Decimal('.01')))}
            require(all(key in role and role[key] == value for key, value in expected.items()),
                    'Preference rank or vote-rate change differs: ' + camp + '.' + str(role['hero_id']))
            checked += 1
        require(data[camp]['top_three'] == (data[camp]['roles'][:3] if data[camp]['eligible_players'] else []),
                'Preference top-three change metadata differs')
    return {'available': True, 'snapshot_date': baseline['snapshot_date'], 'roles_checked': checked,
            'method': 'Independent archived exact-vote rank and displayed vote-rate subtraction'}


def verify_preferences(directory, details, lists, summary, valid_bids):
    """Recount equal-weight votes using only each member's own returned IDs."""
    data = summary['player_preferences']
    require(data.get('schema_version') == 1 and data.get('semantics_version') == 'personal-common-role-v1'
            and data.get('minimum_matches') == 5, 'Preference semantics or minimum sample differs')
    require(data['run_id'] == summary['run_id'] == lists['run_id'] and
            data['snapshot_date'] == summary['snapshot_date'], 'Preference run or date differs')
    names_path = ROOT / 'collector/data/role_names.json'
    names = read(names_path)
    provenance = data['source_provenance']
    for key, expected in {
        'source_file':'全员发布原始汇总.json','source_sha256':summary['source_sha256'],
        'rank_lists_file':'rank_lists.json',
        'rank_lists_sha256':hashlib.sha256((Path(directory)/'rank_lists.json').read_bytes()).hexdigest(),
        'rank_battles_file':'rank_battles.json',
        'rank_battles_sha256':hashlib.sha256((Path(directory)/'rank_battles.json').read_bytes()).hexdigest(),
        'role_names_sha256':hashlib.sha256(names_path.read_bytes()).hexdigest(),
        'daily_roster_passed':True,'effective_matches_verified':len(valid_bids),
        'effective_participants_verified':len(valid_bids)*10,
    }.items():
        require(provenance.get(key) == expected, 'Preference provenance differs: '+key)

    def rounded(value):
        return str((Decimal(value.numerator)/Decimal(value.denominator)).quantize(
            Decimal('.01'),rounding=ROUND_HALF_UP))

    reports={}
    for kind,camp in [('158','hunter'),('157','survivor')]:
        prefix='OGC2_DENFENDER_CHAR_' if camp=='hunter' else 'OGC2_ATTACKER_CHAR_'
        catalog={int(key[len(prefix+'NAME'):]):names[prefix+'FULLNAME'+key[len(prefix+'NAME'):]]+'（'+name+'）'
                 for key,name in names.items() if key.startswith(prefix+'NAME') and
                 not (camp=='survivor' and key==prefix+'NAME1')}
        votes={hero:Fraction(0) for hero in catalog}
        supporters=collections.Counter()
        participants=[]
        public=private=eligible=zero=low=tied=0
        own_records,own_matches,eligible_records,eligible_matches=set(),set(),set(),set()
        board=sorted(lists['ranks'][kind],key=lambda row:row['rank'])
        for rank_row in board:
            avatar=rank_row['key']
            profile=lists['players'][avatar]
            counts,bids=collections.Counter(),set()
            status=profile['history_status']
            if status=='loaded':
                public+=1
                # A member seen in someone else's history contributes only if
                # the match was also returned by that member's own homepage.
                for bid in set(profile['ranked_battle_ids']):
                    require(bid in details['battles'] and avatar in details['battles'][bid]['player_info'],
                            'Personal preference history refers to another or missing participant')
                    extra=details['battles'][bid]['player_info'][avatar]['match_extra_info']
                    if bid in valid_bids and extra['is_escaper']==int(camp=='survivor'):
                        hero=extra['hero_id']
                        require(hero in catalog,'Preference hero is absent from original catalog')
                        counts[hero]+=1; bids.add(bid)
                        own_records.add((bid,avatar)); own_matches.add(bid)
            else:
                require(status=='server_refused' and profile.get('reply_errcode')==405,
                        'Preference history status is unresolved')
                private+=1
            sample=sum(counts.values())
            most_used=sorted(hero for hero,count in counts.items() if count==max(counts.values())) if counts else []
            admitted=status=='loaded' and sample>=5
            if admitted:
                eligible+=1
                share=Fraction(1,len(most_used))
                tied+=len(most_used)>1
                reason=None
                for hero in most_used:
                    votes[hero]+=share; supporters[hero]+=1
                eligible_records.update((bid,avatar) for bid in bids); eligible_matches.update(bids)
            else:
                share=Fraction(0)
                if status!='loaded': reason='private_405'
                elif sample==0: zero+=1; reason='no_effective_same_camp_matches'
                else: low+=1; reason='below_minimum_matches'
            participants.append({'rank':rank_row['rank'],'avatar_id':avatar,'history_status':status,
                'eligible':admitted,'effective_matches':sample,'effective_battle_ids':sorted(bids),
                'hero_counts':[{'hero_id':hero,'name':catalog[hero],'matches':count}
                               for hero,count in sorted(counts.items())],
                'most_used_hero_ids':most_used,
                'vote_per_most_used_role':{'numerator':share.numerator,'denominator':share.denominator},
                'exclusion_reason':reason})
        require(sum(votes.values(),Fraction(0))==eligible,'Preference votes do not conserve one vote per player')
        ordered=sorted(votes,key=lambda hero:(-votes[hero],hero))
        roles=[]
        previous,rank=None,None
        for position,hero in enumerate(ordered,1):
            vote=votes[hero]
            if vote!=previous: rank=position
            roles.append({'rank':rank if eligible else None,'hero_id':hero,'name':catalog[hero],
                          'exact_votes':{'numerator':vote.numerator,'denominator':vote.denominator},
                          'display_votes':rounded(vote),
                          'vote_rate_percent':rounded(vote*100/eligible) if eligible else None,
                          'supporting_players':supporters[hero]})
            previous=vote
        expected={'camp':camp,'board_players':len(board),'public_players':public,'private_players':private,
            'eligible_players':eligible,'insufficient_players':zero+low,'zero_effective_players':zero,
            'low_sample_players':low,'players_with_at_least_one_valid_match':public-zero,
            'public_coverage_percent':rounded(Fraction(public*100,len(board))),
            'eligible_coverage_percent':rounded(Fraction(eligible*100,len(board))),
            'eligible_among_public_percent':rounded(Fraction(eligible*100,public)) if public else None,
            'own_effective_picks':len(own_records),'unique_effective_matches':len(own_matches),
            'eligible_picks':len(eligible_records),'eligible_unique_matches':len(eligible_matches),
            'total_votes':eligible,'players_with_tied_most_used_roles':tied,
            'roles':roles,'top_three':roles[:3] if eligible else [],'participants':participants}
        actual=data[camp]
        for key,value in expected.items():
            observed=actual.get(key)
            if key in ('roles','top_three') and data.get('comparison',{}).get('available'):
                require(isinstance(observed,list) and len(observed)==len(value),
                        'Independent personal preference differs: '+camp+'.'+key)
                observed=[{field:row.get(field) for field in expected_row}
                          for row,expected_row in zip(observed,value)]
            require(observed==value,'Independent personal preference differs: '+camp+'.'+key)
        reports[camp]={key:expected[key] for key in ('board_players','public_players','private_players',
            'eligible_players','insufficient_players','own_effective_picks','total_votes','top_three')}
    comparison_check=verify_preference_comparison(summary)
    return {'passed':True,'minimum_matches':5,'sides':reports,'comparison_check':comparison_check,
            'method':'Independent per-member own-history join; exact equal-weight fractional votes'}


def verify(directory, publication):
    directory, publication = Path(directory), Path(publication)
    lists, details = read(directory / 'rank_lists.json'), read(directory / 'rank_battles.json')
    summary = read(publication / '图片数据与口径.json')
    source = directory / '全员发布原始汇总.json'
    require(lists['phase'] == 'lists_complete' and details['phase'] == 'details_complete',
            'Both collection stages must be complete')
    require(lists['run_id'] == details['run_id'] == summary['run_id'], 'Mixed collection runs')
    previous_roster = None
    roster_record = directory / '每日榜单核验.json'
    saved_roster = read(roster_record) if roster_record.exists() else None
    if summary.get('daily_roster_audit'):
        require(roster_record.exists() and hashlib.sha256(roster_record.read_bytes()).hexdigest() ==
                summary['daily_roster_audit']['sha256'], 'Daily roster audit checksum differs')
    if saved_roster and saved_roster.get('comparison', {}).get('previous_roster_file'):
        previous = saved_roster['comparison']
        previous_path = (ROOT / previous['previous_roster_file']).resolve()
        require(previous_path.is_relative_to(ROOT / 'capture/analysis'), 'Invalid previous roster reference')
        require(hashlib.sha256(previous_path.read_bytes()).hexdigest() == previous['previous_roster_sha256'],
                'Previous daily roster checksum differs')
        previous_roster = read(previous_path)
    roster_check = audit_roster(lists, previous=previous_roster)
    require(roster_check['collection_date'] == summary['snapshot_date'], 'Daily roster date differs')
    if saved_roster:
        require(all(saved_roster.get(key) == roster_check[key] for key in
                    ('run_id', 'collection_date', 'unique_players', 'native_page_event_count', 'sides')),
                'Daily roster audit record differs')
        expected_comparison = roster_check['comparison']
        require(all(saved_roster['comparison'].get(key) == value for key, value in expected_comparison.items()),
                'Daily roster membership comparison differs')
    require(hashlib.sha256(source.read_bytes()).hexdigest() == summary['source_sha256'],
            'Poster source checksum differs')
    for kind in ('158', '157'):
        rows = lists['ranks'][kind]
        require(len(rows) == 300, 'Incomplete top-300 roster')
        require([r['rank'] for r in rows] == list(range(1, 301)), 'Noncontiguous ranks')
        require(len({r['key'] for r in rows}) == 300, 'Repeated rank identity')
        require([r['score'] for r in rows] == sorted((r['score'] for r in rows), reverse=True),
                'Scores are not in rank order')
    requested = {bid for p in lists['players'].values() if p['history_status'] == 'loaded'
                 for bid in p['ranked_battle_ids']}
    require(set(details['battles']) == requested, 'Missing or unexpected match details')
    statuses = collections.Counter(p['history_status'] for p in lists['players'].values())
    require(not any(status in statuses for status in ('pending', 'query_error', 'server_query_error')),
            'Unresolved profile queries')
    for player in lists['players'].values():
        require(player['history_status'] == 'loaded' or
                (player['history_status'] == 'server_refused' and player.get('reply_errcode') == 405),
                'Unavailable profile was not explicitly returned as private')
    baseline = read(directory / 'job.json').get('screen_baseline', {})
    baseline_rows = 0
    for kind, rows in baseline.items():
        for expected in rows:
            actual = lists['ranks'][kind][expected['rank'] - 1]
            require(actual['key'] == expected['avatar_id'] and actual['score'] == expected['score'],
                    'Captured rank disagrees with the open leaderboard baseline')
            baseline_rows += 1
    counts, excluded = collections.Counter(), collections.Counter()
    matched, valid_bids = 0, set()
    for bid, battle in details['battles'].items():
        require(bid == battle['battle_id'], 'Raw match identity mismatch')
        if battle['match_type'] != 1347 or battle['original_match_type'] != 1347:
            excluded['other_modes'] += 1
            continue
        people = battle['player_info']
        if len(people) != 10:
            excluded['incomplete'] += 1
            continue
        camps = collections.Counter(p['match_extra_info']['is_escaper'] for p in people.values())
        require(camps == {0: 2, 1: 8}, 'Invalid camp composition')
        if any(p['match_extra_info'].get('is_ai') != 0 for p in people.values()):
            excluded['ai_or_unknown'] += 1
            continue
        matched += 1
        valid_bids.add(bid)
        for avatar, person in people.items():
            extra = person['match_extra_info']
            require(person['avatar_id'] == avatar and extra.get('g_avatar_id') == avatar,
                    'Participant identity fields disagree')
            require(extra['hero_id'] == extra['hero_id_by_battle_player'], 'Hero identity fields disagree')
            camp = 'survivor' if extra['is_escaper'] else 'hunter'
            counts[(camp, extra['hero_id'])] += 1
    require(matched == summary['match_count'], 'Effective match count differs')
    expected_counts = {(camp, r['hero_id']): r['picks']
                       for camp, side in summary['sides'].items() for r in side['roles']}
    require(dict(counts) == expected_counts, 'Role counts differ from raw match participants')
    require(sum(counts.values()) == summary['participant_picks'] == matched * 10,
            'Participant total differs')
    for camp, side in summary['sides'].items():
        total = sum(n for (c, _), n in counts.items() if c == camp)
        require(total == side['sample_picks'], 'Camp denominator differs')
        for role in side['roles']:
            pct = str((Decimal(role['picks']) * 100 / Decimal(total)).quantize(
                Decimal('.01'), rounding=ROUND_HALF_UP))
            require(pct == role['pick_rate_percent'], 'Rounded percentage differs')
    has_supplemental = 'supplemental_statistics' in summary
    has_preferences = 'player_preferences' in summary
    has_hunter_metrics='hunter_metrics' in summary.get('supplemental_statistics',{})
    require(not has_preferences or has_supplemental, 'Preference issue is missing supplemental cards')
    require(not has_hunter_metrics or has_preferences,'Hunter-metric issue is missing player preference cards')
    expected_pages = 9 if has_hunter_metrics else 8 if has_preferences else 6 if has_supplemental else 4
    require(len(summary['images']) == expected_pages and
            summary.get('page_count', 4) == expected_pages, 'Publication page count differs')
    require(summary.get('template_version', 0) < 6 or has_supplemental,
            'Six-page template is missing supplemental data')
    labels = ['封面', '追捕出场率', '逃生出场率']
    if has_supplemental:
        labels += ['追捕组合', '逃生表现']
    if has_hunter_metrics:
        labels += ['追捕表现']
    if has_preferences:
        labels += (['榜前追捕常用角色', '榜前逃生常用角色'] if summary.get('preference_layout_version',1)>=2 else
                   ['追捕常用角色', '逃生常用角色'])
    labels += ['统计口径说明']
    require([item['name'] for item in summary['images']] ==
            [f"{index:02}_{label}_{summary['snapshot_date']}.png" for index, label in enumerate(labels, 1)],
            'Publication image sequence differs')
    supplemental_check = verify_supplemental(directory, details, summary, valid_bids) if has_supplemental else None
    if has_supplemental:
        expected_semantics=('full-response-per-pick-v3' if summary.get('template_version',0)>=8 else
                            'full-response-per-pick-v2' if summary.get('template_version',0)>=7 else
                            'full-response-per-pick-v1')
        require(summary['supplemental_statistics']['metric_semantics_version']==expected_semantics,
                'Control metric semantics disagree with the archived template version')
    preference_check = verify_preferences(directory, details, lists, summary, valid_bids) if has_preferences else None
    role_frame_check = verify_role_frames(summary,directory) if summary.get('template_version',0) >= 7 else None
    for info in summary['images']:
        path = publication / info['name']
        require(hashlib.sha256(path.read_bytes()).hexdigest() == info['sha256'], 'Image checksum differs')
        with Image.open(path) as image:
            require(image.size == (1080, 1440) == tuple(info['size']), 'Incorrect image aspect ratio')
            image.verify()
        avatar_checks = info.get('avatar_scale_checks', [])
        for index, check in enumerate(avatar_checks):
            require(check['avatar_height'] > check['rank_digit_height'], 'Portrait is smaller than its rank digits')
            if summary.get('template_version', 0) >= 5:
                require(check['avatar_box'][0] - check['rank_box'][2] >= 10 and
                        check['name_box'][0] - check['avatar_box'][2] >= 10,
                        'Rank digits, portrait and name are too close')
                if index:
                    require(check['avatar_box'][1] >= avatar_checks[index-1]['avatar_box'][3],
                            'Portraits overlap adjacent rows')
        for check in info.get('header_layout_checks', []):
            require(check['portrait_box'][0] - check['comparison_box'][2] >= 24,
                    'Header portrait overlaps comparison date')
        for check in info.get('metric_layout_checks', []):
            require(check['value_top_padding'] >= 18 and check['label_bottom_padding'] >= 10,
                    'Metric text touches its frame')
    changes_checked = 0
    full_response_check = None
    if details.get('full_response_storage'):
        from analyze_full_response_fields import analyze
        full = analyze(directory)
        if summary.get('full_response_archive'):
            require(summary['full_response_archive']['sha256'] == full['sha256'],
                    'Full response archive checksum differs from the publication')
        full_response_check = {key: full[key] for key in
            ('passed', 'unique_battles', 'player_records', 'field_paths', 'sha256')}
    comparison = summary.get('comparison', {})
    if comparison.get('available'):
        baseline_path = (ROOT / comparison['file']).resolve()
        require(hashlib.sha256(baseline_path.read_bytes()).hexdigest() == comparison['sha256'],
                'Comparison baseline changed')
        baseline = read(baseline_path)
        for camp, side in summary['sides'].items():
            old = {role['hero_id']: role for role in baseline['sides'][camp]['roles']}
            for role in side['roles']:
                if role['hero_id'] not in old:
                    require(role['change_status'] == 'new' and role['rank_change'] is None,
                            'New entry has an invented previous rank')
                    continue
                previous = old[role['hero_id']]
                require(role['rank_change'] == previous['rank'] - role['rank'], 'Rank movement differs')
                expected = Decimal(role['pick_rate_percent']) - Decimal(previous['pick_rate_percent'])
                require(Decimal(role['rate_change_pp']) == expected, 'Percentage-point movement differs')
                changes_checked += 1
    return {'run_id': summary['run_id'], 'snapshot_date': summary['snapshot_date'],
            'passed': True, 'ranks_each': 300, 'screen_baseline_rows_checked': baseline_rows,
            'profile_statuses': dict(statuses), 'raw_matches': len(requested), 'valid_matches': matched,
            'excluded_matches': dict(excluded), 'participant_picks': sum(counts.values()),
            'roles_checked': len(counts), 'images_checked': len(summary['images']),
            'role_changes_checked': changes_checked, 'comparison_date': comparison.get('snapshot_date'),
            'full_response_check': full_response_check,
            'supplemental_check': supplemental_check,
            'role_frame_check': role_frame_check,
            'player_preference_check': preference_check,
            'daily_roster_check': {key: roster_check[key] for key in
                ('passed', 'collection_date', 'unique_players', 'native_page_event_count', 'comparison')},
            'method': 'Independent direct count of raw player_info; same-match duplicate roles count per person'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--publication', type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.directory, args.publication)
    (args.publication / '数据独立复核.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report))
