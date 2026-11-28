"""Count actual uses from each capture's board-bound personal histories."""
import collections

from build_daily_posters import percentage
from player_preferences import _catalog


def select_board_records(snapshots, records, *, camps=('hunter', 'survivor')):
    """Match each snapshot's own public histories to verified same-camp appearances."""
    effective = {(row[0], row[1]): row for row in records}
    rank_type = {'hunter': '158', 'survivor': '157'}
    members = {camp: set() for camp in camps}
    public = {camp: set() for camp in members}
    selected = set()
    batches = []
    for lists in snapshots:
        batch_keys = set()
        for camp in members:
            for rank in lists['ranks'][rank_type[camp]]:
                avatar = rank.get('key') or rank['avatar_info']['eid']
                members[camp].add(avatar)
                profile = lists['players'][avatar]
                if profile.get('history_status') != 'loaded':
                    continue
                public[camp].add(avatar)
                for bid in set(profile.get('ranked_battle_ids', [])):
                    key = (bid, avatar)
                    record = effective.get(key)
                    if record is not None and record[2] == camp:
                        batch_keys.add(key)
        added = batch_keys - selected
        selected.update(batch_keys)
        batches.append({'run_id': lists['run_id'], 'effective_own_record_rows': len(batch_keys),
                        'added_unique_records': len(added)})
    return sorted(effective[key] for key in selected), members, public, batches


def summarize_board_usage(sources, records, role_names):
    selected_records, members, public, batches = select_board_records(
        (lists for _, lists, _ in sources), records)
    raw_record_rows = sum(batch['effective_own_record_rows'] for batch in batches)
    result = {
        'semantics_version': 'board-player-own-usage-v1',
        'run_id': sources[-1][1]['run_id'], 'membership_scope': 'all_collected_boards',
        'deduplication_key': ['battle_id', 'avatar_id'],
        'definition': '逐批采用当时本阵营榜前300及其当批本人主页返回记录，保留有效同阵营出场，跨批按玩家与对局去重。',
        'usage_definition': '每次有效本人出场计一次实际使用；1场即计，同一玩家的不同对局分别累计。',
        'rate_definition': '角色实际使用次数除以该阵营榜前本人有效出场总次数。',
        'raw_record_rows': raw_record_rows, 'sample_picks': len(selected_records),
        'duplicate_record_rows_removed': raw_record_rows - len(selected_records),
        'unique_effective_matches': len({row[0] for row in selected_records}),
        'effective_players': len({row[1] for row in selected_records}),
        'batches': batches,
    }
    for camp in members:
        catalog = _catalog(role_names, camp)
        own = [row for row in selected_records if row[2] == camp]
        counts = collections.Counter(row[3] for row in own)
        per_player = collections.defaultdict(list)
        supporters = collections.defaultdict(set)
        for record in own:
            per_player[record[1]].append(record)
            supporters[record[3]].add(record[1])
        roles, previous, rank = [], None, 0
        for position, (hero, picks) in enumerate(sorted(counts.items(), key=lambda item: (-item[1], item[0])), 1):
            if picks != previous:
                rank = position
            roles.append({'hero_id': hero, 'name': catalog[hero], 'picks': picks,
                          'usage_rate_percent': percentage(picks, len(own)), 'rank': rank,
                          'players_using_role': len(supporters[hero])})
            previous = picks
        participants = []
        for avatar in sorted(members[camp]):
            person = per_player[avatar]
            hero_counts = collections.Counter(row[3] for row in person)
            participants.append({
                'avatar_id': avatar, 'picks': len(person),
                'effective_battle_ids': sorted(row[0] for row in person),
                'hero_counts': [{'hero_id': hero, 'name': catalog[hero], 'picks': picks}
                                for hero, picks in sorted(hero_counts.items())],
            })
        result[camp] = {
            'board_players': len(members[camp]), 'public_archive_players': len(public[camp]),
            'no_public_archive_players': len(members[camp] - public[camp]),
            'players_with_samples': len([avatar for avatar, rows in per_player.items() if rows]),
            'public_without_valid_samples': len(public[camp] - set(row[1] for row in own)),
            'sample_picks': len(own), 'unique_effective_matches': len({row[0] for row in own}),
            'roles': roles, 'zero_sample_role_ids': sorted(set(catalog) - set(counts)),
            'participants': participants,
        }
    return result, selected_records
