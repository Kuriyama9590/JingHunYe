"""Verify every full payload and inventory fields without inferring missing values."""
import argparse
import collections
import hashlib
import json
import re
from pathlib import Path

from full_response_archive import iter_full_responses

# These paths are confirmed ID-keyed maps in actual public responses.  Only
# their inventory paths are grouped; the original JSONL is never rewritten.
_DYNAMIC_KEY_PATHS = frozenset((
    'battle.ranking_statistic',
    'battle.lose_credit_point_ids_info',
    'player.match_extra_info.avatar_hero_id',
    'player.camp_ids',
    'player.map_pass_time',
    'player.match_extra_info.badge_info_dict',
))


def analyze(directory, *, write_report=True):
    directory = Path(directory)
    details = json.loads((directory / 'rank_battles.json').read_text(encoding='utf-8'))
    storage = details.get('full_response_storage')
    if not storage:
        raise ValueError('This historical collection did not preserve full endpoint fields')
    path = directory / 'rank_battles_full.jsonl'
    expected = details['full_response_index']
    if set(expected) != set(details['battles']):
        raise ValueError('Some compact battles have no complete original response')
    fields, seen = {}, set()
    players, count = 0, 0

    def walk(value, prefix):
        item = fields.setdefault(prefix, {'occurrences': 0, 'null': 0, 'zero': 0, 'types': collections.Counter()})
        item['occurrences'] += 1
        item['types'][type(value).__name__] += 1
        item['null'] += value is None
        item['zero'] += type(value) in (int, float) and value == 0
        if isinstance(value, dict):
            for key, child in value.items():
                key = '*' if prefix in _DYNAMIC_KEY_PATHS or key.isdigit() else key
                walk(child, prefix + '.' + key)
        elif isinstance(value, list):
            for child in value:
                walk(child, prefix + '[]')

    for index, digest, record in iter_full_responses(path, details['run_id']):
        count += 1
        bid = record['battle_id']
        entry = expected.get(bid)
        if entry is None:
            raise ValueError('Unrequested match in full response archive')
        if index != entry['record_index']:
            continue  # Earlier replies are retained; the last verified reply is authoritative.
        if digest != entry['line_sha256']:
            raise ValueError('Full response record checksum differs: ' + bid)
        seen.add(bid)
        battle, compact = record['battle'], details['battles'][bid]
        for key in ('battle_id', 'match_type', 'original_match_type', 'game_start_time'):
            if battle.get(key) != compact.get(key):
                raise ValueError('Full and compact match metadata disagree: ' + key)
        if set(battle.get('player_info', {})) != set(compact['player_info']):
            raise ValueError('Full and compact participant identities disagree')
        for key, value in battle.items():
            if key != 'player_info':
                walk(value, 'battle.' + key)
        for avatar, person in battle.get('player_info', {}).items():
            players += 1
            raw_extra = person.get('match_extra_info', {})
            saved_extra = compact['player_info'][avatar]['match_extra_info']
            for key in ('hero_id', 'hero_skin_id', 'g_avatar_id', 'is_escaper', 'is_win', 'is_tie', 'is_ai'):
                if raw_extra.get(key) != saved_extra.get(key):
                    raise ValueError('Full and compact participant fields disagree: ' + key)
            for key, value in person.items():
                walk(value, 'player.' + key)
    if seen != set(expected) or count != storage['records']:
        raise ValueError('Full response archive is incomplete')
    categories = {'时长': r'duration|elapsed|time_cost|cost_time|game_time|total_time|time_use|used_time|map_pass_time',
                  '伤害及命中受伤相关': r'damage|hurt|hit_count|hit_records|total_loss_hp', '救援': r'rescue|save|help',
                  '破译': r'decode|decrypt|decipher|repair|crack',
                  # Match field-name tokens, not an incidental substring in an ID.
                  'MVP': r'(?:^|[._])(?:mvp|best_player)(?=$|[._\[])',
                  '评分': r'rating|score|grade|evaluate'}
    with path.open('rb') as stream:
        file_hash = hashlib.file_digest(stream, 'sha256').hexdigest()
    report = {'run_id': details['run_id'], 'passed': True, 'file': path.name,
              'sha256': file_hash,
              'records_retained': count, 'unique_battles': len(seen), 'player_records': players,
              'field_paths': len(fields),
              'metric_field_candidates': {name: [field for field in sorted(fields) if re.search(pattern, field, re.I)]
                                          for name, pattern in categories.items()},
              'notes': ['完整对局和玩家字段保存在JSONL的battle对象中，未筛除AI对局。',
                        '字段缺失、null与数值0分别保留；不补零、不推测未返回指标。',
                        '候选名称仅用于查找原始字段，不保证语义或计量单位；以接口字段和游戏说明为准。'],
              'fields': {key: {**item, 'types': dict(item['types'])} for key, item in sorted(fields.items())}}
    if write_report:
        (directory / '全字段覆盖与校验.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args()
    result = analyze(args.directory)
    print(json.dumps({key: value for key, value in result.items() if key != 'fields'}, ensure_ascii=True))
