"""Compare role rankings with one explicitly dated, complete prior publication."""
import hashlib
import json
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path


def validate_baseline(baseline, current):
    if date.fromisoformat(baseline['snapshot_date']) >= date.fromisoformat(current['snapshot_date']):
        raise ValueError('对比基准必须早于本期采集日期')
    if baseline['policy_version'] != current['policy_version'] or baseline['top_each'] != current['top_each']:
        raise ValueError('两期统计口径或榜单范围不同，不能直接比较')
    for camp in ('hunter', 'survivor'):
        side = baseline['sides'][camp]
        roles = side['roles']
        if (not isinstance(side['sample_picks'], int) or side['sample_picks'] <= 0 or
                any(not isinstance(r['hero_id'], int) or r['hero_id'] <= 0 or
                    not isinstance(r['picks'], int) or r['picks'] <= 0 for r in roles)):
            raise ValueError('上期角色编号或人次无效')
        if not roles or sum(r['picks'] for r in roles) != side['sample_picks']:
            raise ValueError('上期角色名单不完整或人次合计不符')
        if len({r['hero_id'] for r in roles}) != len(roles):
            raise ValueError('上期角色编号重复')
        ordered = sorted(roles, key=lambda r: (-r['picks'], r['hero_id']))
        last, rank = None, 0
        for index, role in enumerate(ordered, 1):
            if role['picks'] != last:
                rank = index
            last = role['picks']
            rate = (Decimal(role['picks']) * 100 / Decimal(side['sample_picks'])).quantize(
                Decimal('.01'), rounding=ROUND_HALF_UP)
            if role['rank'] != rank or Decimal(role['pick_rate_percent']) != rate:
                raise ValueError('上期名次或百分比与图中人次不一致')


def attach_comparison(current, baseline_path=None, root=None):
    if baseline_path is None and root is not None:
        candidates = []
        folder = Path(root) / 'outputs/daily_images'
        for path in list(folder.glob('*/**/图片数据与口径.json')) + list(folder.glob('*/baseline_from_images.json')):
            value = json.loads(path.read_text(encoding='utf-8'))
            if (value.get('snapshot_date', '') < current['snapshot_date'] and value.get('sides')
                    and not value.get('preview_only')):
                validate_baseline(value, current)
                official = path.parent.name in (value.get('run_id', '') + '_四图', value.get('run_id', '') + '_六图')
                candidates.append((value['snapshot_date'], official, value.get('collected_at', ''), path))
        if candidates:
            baseline_path = max(candidates, key=lambda r: (r[0], r[1], r[2]))[3]
    if baseline_path is None:
        current['comparison'] = {'available': False, 'label': '暂无上期对比'}
        return
    path = Path(baseline_path).resolve()
    payload = path.read_bytes()
    baseline = json.loads(payload)
    validate_baseline(baseline, current)
    gap = (date.fromisoformat(current['snapshot_date']) - date.fromisoformat(baseline['snapshot_date'])).days
    short = date.fromisoformat(baseline['snapshot_date']).strftime('%m.%d')
    current['comparison'] = {'available': True, 'snapshot_date': baseline['snapshot_date'],
        'calendar_gap_days': gap, 'label': ('较昨日' if gap == 1 else '较上期') + short,
        'file': path.relative_to(root).as_posix() if root and path.is_relative_to(root) else str(path),
        'sha256': hashlib.sha256(payload).hexdigest(), 'origin': baseline.get('origin', 'publication manifest'),
        'rate_change_definition': '本期显示出场率减去上期显示出场率，单位为百分点；保留两位小数'}
    for camp, side in current['sides'].items():
        previous = {r['hero_id']: r for r in baseline['sides'][camp]['roles']}
        for role in side['roles']:
            old = previous.get(role['hero_id'])
            if old is None:
                role['change_status'] = 'new'
                role['rank_change'] = role['rate_change_pp'] = None
                continue
            role.update(change_status='compared', previous_rank=old['rank'],
                        previous_pick_rate_percent=old['pick_rate_percent'],
                        rank_change=old['rank'] - role['rank'],
                        rate_change_pp=str((Decimal(role['pick_rate_percent']) - Decimal(old['pick_rate_percent'])).quantize(Decimal('.01'))))


def validate_preference_baseline(baseline, current):
    """Require complete equal-player vote tables with matching daily semantics."""
    if date.fromisoformat(baseline['snapshot_date']) >= date.fromisoformat(current['snapshot_date']):
        raise ValueError('常用角色对比基准必须早于本期')
    previous, preferences = baseline['player_preferences'], current['player_preferences']
    if (baseline['top_each'] != current['top_each'] or
            baseline['policy_version'] != current['policy_version'] or
            any(previous[key] != preferences[key] for key in ('semantics_version', 'minimum_matches'))):
        raise ValueError('常用角色两期统计口径或榜单范围不同')
    if previous['snapshot_date'] != baseline['snapshot_date']:
        raise ValueError('常用角色基准日期不一致')
    for camp in ('hunter', 'survivor'):
        side = previous[camp]
        eligible, roles = side['eligible_players'], side['roles']
        if (type(eligible) is not int or eligible < 0 or not roles or
                side['board_players'] != baseline['top_each'] or
                len({role['hero_id'] for role in roles}) != len(roles)):
            raise ValueError('常用角色基准名单不完整')
        votes = {}
        for role in roles:
            exact = role['exact_votes']
            if (type(role['hero_id']) is not int or role['hero_id'] < 1 or
                    type(exact['numerator']) is not int or exact['numerator'] < 0 or
                    type(exact['denominator']) is not int or exact['denominator'] < 1):
                raise ValueError('常用角色基准票数无效')
            votes[role['hero_id']] = Fraction(exact['numerator'], exact['denominator'])
        if sum(votes.values(), Fraction(0)) != eligible:
            raise ValueError('常用角色基准票数合计与参与人数不符')
        previous_vote, rank = None, None
        for position, role in enumerate(sorted(roles, key=lambda row: (-votes[row['hero_id']], row['hero_id'])), 1):
            vote = votes[role['hero_id']]
            if vote != previous_vote:
                rank = position
            previous_vote = vote
            rate = (Decimal(vote.numerator) * 100 / Decimal(vote.denominator) / eligible).quantize(
                Decimal('.01'), rounding=ROUND_HALF_UP) if eligible else None
            if role['rank'] != (rank if eligible else None) or role['vote_rate_percent'] != (str(rate) if eligible else None):
                raise ValueError('常用角色基准名次或票占比不符')


def attach_preference_comparison(current, baseline_path=None, root=None):
    """Attach dated preference changes using the complete previous vote tables."""
    preferences = current['player_preferences']
    if baseline_path is None and root is not None:
        candidates = []
        for path in (Path(root) / 'outputs/daily_images').glob('*/**/图片数据与口径.json'):
            baseline = json.loads(path.read_text(encoding='utf-8'))
            if (baseline.get('snapshot_date', '') >= current['snapshot_date'] or
                    baseline.get('preview_only') or not baseline.get('player_preferences')):
                continue
            try:
                validate_preference_baseline(baseline, current)
            except (ValueError, KeyError, TypeError):
                continue
            official = path.parent.name in (baseline.get('run_id', '') + '_八图',
                                             baseline.get('run_id', '') + '_九图')
            candidates.append((baseline['snapshot_date'], official, baseline.get('collected_at', ''), path))
        if candidates:
            baseline_path = max(candidates, key=lambda row: row[:3])[3]
    if baseline_path is None:
        preferences['comparison'] = {'available': False, 'label': '暂无上期对比'}
        return
    path = Path(baseline_path).resolve()
    payload = path.read_bytes()
    baseline = json.loads(payload)
    if not baseline.get('player_preferences'):
        preferences['comparison'] = {'available': False, 'label': '暂无上期对比'}
        return
    validate_preference_baseline(baseline, current)
    gap = (date.fromisoformat(current['snapshot_date']) - date.fromisoformat(baseline['snapshot_date'])).days
    short = date.fromisoformat(baseline['snapshot_date']).strftime('%m.%d')
    preferences['comparison'] = {
        'available': True, 'snapshot_date': baseline['snapshot_date'], 'calendar_gap_days': gap,
        'label': ('较昨日' if gap == 1 else '较上期') + short,
        'file': path.relative_to(root).as_posix() if root and path.is_relative_to(root) else str(path),
        'sha256': hashlib.sha256(payload).hexdigest(),
        'rank_change_definition': '上期常用角色名次减去本期名次，同票并列并跳位',
        'rate_change_definition': '本期图示常用角色票占比减去上期图示票占比，单位为百分点；保留两位小数',
    }
    for camp in ('hunter', 'survivor'):
        previous = {role['hero_id']: role for role in baseline['player_preferences'][camp]['roles']}
        for role in preferences[camp]['roles']:
            old = previous.get(role['hero_id'])
            if old is None or old['rank'] is None or role['rank'] is None:
                role.update(change_status='new' if old is None else 'unavailable',
                            previous_rank=None, previous_vote_rate_percent=None,
                            rank_change=None, rate_change_pp=None)
                continue
            role.update(change_status='compared', previous_rank=old['rank'],
                        previous_vote_rate_percent=old['vote_rate_percent'],
                        rank_change=old['rank'] - role['rank'],
                        rate_change_pp=str((Decimal(role['vote_rate_percent']) -
                                            Decimal(old['vote_rate_percent'])).quantize(Decimal('.01'))))
        preferences[camp]['top_three'] = preferences[camp]['roles'][:3] if preferences[camp]['eligible_players'] else []
