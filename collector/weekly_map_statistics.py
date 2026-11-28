"""Map results and hunter picks from this week's accepted offline captures."""
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from board_player_usage import select_board_records
from build_daily_posters import CST, ROOT, percentage, prepare
from daily_roster_audit import audit_roster
from full_response_archive import iter_full_responses


MAP_NAMES = {
    5000110: '惊魂马戏团',
    5000210: '惊魂火车站',
    5000310: '惊魂码头',
    5000410: '惊魂不夜楼',
}
FLAGS = {'win': (1, 0), 'tie': (0, 1), 'loss': (0, 0)}


def read_json(path):
    return json.loads(path.read_bytes())


def read_batch(directory):
    checksum = read_json(directory / '归档文件校验.json')['files']
    source_file = '全员发布原始汇总.json'
    compact_file = 'rank_battles.json'
    full_file = 'rank_battles_full.jsonl'
    for filename in (source_file, compact_file, full_file, 'rank_lists.json'):
        with (directory / filename).open('rb') as stream:
            actual = hashlib.file_digest(stream, 'sha256').hexdigest()
        if actual != checksum[filename]['sha256']:
            raise ValueError(f'{directory.name} 的 {filename} 与归档校验不符')
    source = read_json(directory / source_file)
    compact = read_json(directory / compact_file)
    lists = read_json(directory / 'rank_lists.json')
    if (source['stat_scope'] != 'all_participants' or
            not directory.name == source['run_id'] == compact['run_id'] == lists['run_id']):
        raise ValueError('全员来源与采集批次不符')
    audit_roster(lists)
    names, battles, records, _ = prepare(source)
    finished = datetime.fromtimestamp(source['finished_at'], CST)
    if any(datetime.fromisoformat(stamp) > finished for stamp in battles.values()):
        raise ValueError('有效对局的开局时间晚于采集完成时间')
    hunters = defaultdict(list)
    for bid, avatar, camp, hero, outcome in records:
        if camp == 'hunter':
            hunters[bid].append((avatar, hero, outcome))
    matches = {}
    index = compact['full_response_index']
    for row_number, digest, row in iter_full_responses(directory / full_file, directory.name):
        bid = row['battle_id']
        if bid not in battles or index[bid]['record_index'] != row_number:
            continue
        if index[bid]['line_sha256'] != digest:
            raise ValueError('对局原始行与索引不符')
        battle = row['battle']
        map_ids = [item for item in battle['map_ids'] if item]
        if len(map_ids) != 1 or map_ids[0] not in MAP_NAMES:
            raise ValueError(f'请核对本期地图编号 {map_ids}')
        if datetime.fromtimestamp(battle['game_start_time'], CST).isoformat() != battles[bid]:
            raise ValueError('原始开局时间与全员样本不符')
        pair = hunters[bid]
        for avatar, hero, result in pair:
            extra = battle['player_info'][avatar]['match_extra_info']
            if (extra['is_escaper'] != 0 or extra['hero_id'] != hero or
                    (extra['is_win'], extra['is_tie']) != FLAGS[result]):
                raise ValueError('追捕选角或胜负与全员样本不符')
        # prepare() already reconciles the results of both hunters and all eight survivors.
        matches[bid] = (battles[bid], map_ids[0], pair[0][2],
                        tuple(sorted((avatar, hero) for avatar, hero, _ in pair)))
    if matches.keys() != battles.keys():
        raise ValueError('部分有效对局缺少权威地图详情')
    return matches, {hero: name for (camp, hero), name in names.items() if camp == 'hunter'}, lists


def outcome_summary(outcomes):
    n = sum(outcomes.values())
    return {
        'games': n,
        **{label: {'count': outcomes[result],
                   'percent': percentage(outcomes[result], n) if n else None}
           for result, label in [('win', 'hunter_win'), ('tie', 'draw'), ('loss', 'escape_win')]},
    }


def summarize_week(as_of: date, archive_root: Path = ROOT / 'capture/analysis'):
    monday = as_of - timedelta(days=as_of.weekday())
    matches, names, sources, snapshots = {}, {}, [], []
    for receipt_path in sorted(archive_root.glob('*/采集验收.json')):
        receipt = read_json(receipt_path)
        if not (receipt['passed'] and receipt['status'] in ('complete', 'archived_with_missing_details') and
                monday <= date.fromisoformat(receipt['collection_date']) <= as_of):
            continue
        directory = receipt_path.parent
        if receipt['run_id'] != directory.name:
            raise ValueError('验收记录与所在批次不符')
        incoming, batch_names, lists = read_batch(directory)
        snapshots.append(lists)
        for hero, name in batch_names.items():
            if hero in names and names[hero] != name:
                raise ValueError('同一追捕角色的名称不一致')
        names.update(batch_names)
        before = len(matches)
        for bid, row in incoming.items():
            if bid in matches and matches[bid] != row:
                raise ValueError('跨批重复对局的地图、时间、胜负或选角不一致')
            matches[bid] = row
        sources.append({'batch': directory.name, 'collection_date': receipt['collection_date'],
                        'status': receipt['status'], 'valid_games': len(incoming), 'new_games': len(matches) - before,
                        'hunter_board_size': lists['top_each'],
                        'unavailable_details': receipt.get('missing_match_details', 0)})
    if not matches:
        raise ValueError(f'{monday} 至 {as_of} 的已验收归档内没有有效对局')

    outcomes = {map_id: Counter() for map_id in MAP_NAMES}
    stamps = []
    for stamp, map_id, result, _ in matches.values():
        stamps.append(stamp)
        outcomes[map_id][result] += 1

    # Resolve match details across the whole week, keeping membership bound to the
    # snapshot that returned the player's own history (including players who left the board).
    hunter_records = ((bid, avatar, 'hunter', hero, result)
                      for bid, (_, _, result, pair) in matches.items() for avatar, hero in pair)
    selected, members, public, batch_usage = select_board_records(snapshots, hunter_records, camps=('hunter',))
    for source, usage in zip(sources, batch_usage, strict=True):
        source['board_hunter_picks'] = usage['effective_own_record_rows']
        source['new_board_hunter_picks'] = usage['added_unique_records']
    picks = {map_id: Counter() for map_id in MAP_NAMES}
    players, board_games = defaultdict(set), defaultdict(set)
    for bid, avatar, _, hero, _ in selected:
        map_id = matches[bid][1]
        picks[map_id][hero] += 1
        players[map_id].add(avatar)
        board_games[map_id].add(bid)
    maps = []
    for map_id, name in MAP_NAMES.items():
        stats = outcome_summary(outcomes[map_id])
        n = picks[map_id].total()
        ranking, last_count, rank = [], None, 0
        for position, (hero, count) in enumerate(sorted(picks[map_id].items(), key=lambda x: (-x[1], x[0])), 1):
            if count != last_count:
                rank, last_count = position, count
            ranking.append({'rank': rank, 'hero_id': hero, 'name': names[hero],
                            'picks': count, 'percent': percentage(count, n)})
        maps.append({'map_id': map_id, 'name': name, **stats,
                     'hunter_picks': n, 'hunter_roles': ranking,
                     'players_with_hunter_picks': len(players[map_id]),
                     'games_with_hunter_picks': len(board_games[map_id])})
    overall = outcome_summary(sum(outcomes.values(), Counter()))
    if overall['games'] != len(matches):
        raise ValueError('四图总局数与去重后的有效对局不符')
    return {
        'as_of': as_of.isoformat(), 'week_start': monday.isoformat(),
        'collection_first_date': min(s['collection_date'] for s in sources),
        'collection_last_date': max(s['collection_date'] for s in sources),
        'actual_first_start': min(stamps), 'actual_last_start': max(stamps),
        'sources': sources, 'overall': overall, 'maps': maps,
        'board_hunter_sample': {
            'board_players': len(members['hunter']), 'public_players': len(public['hunter']),
            'players_with_picks': len(set().union(*players.values())),
            'games_with_picks': sum(len(ids) for ids in board_games.values()), 'picks': len(selected),
            'deduplication_key': ['battle_id', 'avatar_id'],
        },
        'game_scope': '按北京时间采集日期选取本周各验收批次，纳入其中所有已核验的完整真人巅峰 2v8。'
                      '样本来自两榜公开战绩，包括早于本周开局的对局，按对局 ID 跨批去重。',
        'partial_batch_definition': '对验收标记为缺失部分详情的批次，仅纳入有完整记录且通过核验的有效对局。',
        'outcome_definition': '追捕胜、平局、逃生胜各自除以同一范围的有效局数。总体按全部有效局计算。',
        'difference_definition': '胜率差以未取整的原始比例之差计算，最后显示到小数点后两位。',
        'pick_definition': '逐批核对采集时的追捕榜与同批本人公开战绩，只计本人担任追捕的有效选角。'
                           '同一玩家同一场跨批只计一次，两个符合条件的玩家同场各计一次。'
                           '选用占比＝角色在本图的选用次数÷本图所有符合条件的选角次数，同次数并列。',
    }
