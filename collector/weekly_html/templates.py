"""Art-directed HTML/CSS templates for the 15-page Douyin 3:4 weekly report.

Visual design & layout system owned by the Visual Director (Antigravity).
Data mapping & Playwright rendering pipeline are supplied by collector/render_weekly_html.py.
"""
from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any


STYLES_PATH = Path(__file__).resolve().parent / 'styles.css'


def _esc(value: Any) -> str:
    return escape('' if value is None else str(value), quote=True)


def _split_role_name(full_name: str) -> tuple[str, str]:
    """Split '礼温（血衣教师）' -> ('礼温', '血衣教师')."""
    text = str(full_name or '').strip()
    if '（' in text and text.endswith('）'):
        base, alias = text.split('（', 1)
        return base.strip(), alias[:-1].strip()
    if '(' in text and text.endswith(')'):
        base, alias = text.split('(', 1)
        return base.strip(), alias[:-1].strip()
    return text, ''


def _document(body_html: str, css_href: str, page_title: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=1080, initial-scale=1" />
  <title>{_esc(page_title)}</title>
  <link rel="stylesheet" href="{_esc(css_href)}" />
</head>
<body>
{body_html}
</body>
</html>
"""


def _chrome_page(
    *,
    css_href: str,
    page_title: str,
    page_class: str,
    bg_uri: str,
    kicker: str,
    kicker_variant: str = '',
    date_text: str,
    title: str,
    subtitle: str,
    scope_pill: str = '',
    scope_variant: str = '',
    podium_avatars: list[str] | None = None,
    body_html: str,
    footer_note: str = '',
    page_index: int,
    page_total: int = 15,
) -> str:
    kicker_cls = f'kicker kicker--{kicker_variant}' if kicker_variant else 'kicker'
    pill_cls = f'scope-pill scope-pill--{scope_variant}' if scope_variant else 'scope-pill'

    podium_html = ''
    if podium_avatars:
        imgs = ''.join(
            f'<img class="header-podium-avatar" src="{_esc(uri)}" alt="" />'
            for uri in podium_avatars[:3]
            if uri
        )
        podium_html = f'<div class="header-podium">{imgs}</div>'

    pill_html = f'<span class="{pill_cls}">{_esc(scope_pill)}</span>' if scope_pill else ''
    note_html = f'<div class="footer-note">{footer_note}</div>' if footer_note else ''

    inner = f"""
<div class="page {page_class}">
  <img class="bg-art" src="{_esc(bg_uri)}" alt="" />
  <div class="bg-scrim"></div>
  <div class="bg-grain"></div>

  <main class="safe-frame">
    <header class="page-header">
      <div class="header-meta">
        <div class="{kicker_cls}"><span class="kicker-dot"></span><span>{_esc(kicker)}</span></div>
        <div class="date-chip">{_esc(date_text)}</div>
      </div>
      <div class="header-main-row">
        <h1 class="page-title">{_esc(title)}</h1>
        {podium_html}
      </div>
      <div class="header-sub-row">
        <div class="page-subtitle">{_esc(subtitle)}</div>
        {pill_html}
      </div>
    </header>

    <section class="page-body">
      {body_html}
    </section>

    <footer class="page-footer">
      {note_html}
      <div class="footer-bar">
        <span>逃出惊魂夜 · 巅峰 2v8 周报</span>
        <span class="page-num">{page_index:02d} / {page_total:02d}</span>
      </div>
    </footer>
  </main>
</div>
"""
    return _document(inner, css_href, page_title)


# ---------------------------------------------------------------------------
# 01. Cover Page
# ---------------------------------------------------------------------------
def render_cover_page(data: dict[str, Any], css_href: str) -> str:
    pills_html = ''.join(
        f'<span class="cover-pill">{_esc(p["label"])} <strong>{_esc(p["value"])}</strong></span>'
        for p in data.get('pills', [])
    )
    inner = f"""
<div class="page page--cover">
  <img class="bg-art" src="{_esc(data['bg_uri'])}" alt="" />
  <div class="bg-scrim"></div>
  <div class="bg-grain"></div>

  <main class="safe-frame">
    <div class="cover-top">
      <div class="cover-masthead">
        <span class="cover-brand">NIGHTMARE ESCAPE · WEEKLY META</span>
        <span class="cover-issue">{_esc(data['date_text'])} · {_esc(data.get('issue_label', '周报'))}</span>
      </div>
      <div class="cover-title-block">
        <div class="cover-eyebrow">{_esc(data.get('eyebrow', '逃出惊魂夜'))}</div>
        <h1 class="cover-headline">{_esc(data.get('headline', '巅峰排行榜'))}</h1>
      </div>
      <div class="cover-pills">{pills_html}</div>
    </div>
  </main>
</div>
"""
    return _document(inner, css_href, '01 封面')


# ---------------------------------------------------------------------------
# 02. Weekly Briefing Page
# ---------------------------------------------------------------------------
def render_briefing_page(data: dict[str, Any], css_href: str) -> str:
    deltas_html = []
    for item in data['changes']:
        camp = item['camp']
        camp_cls = 'delta-card--hunter' if camp == 'hunter' else 'delta-card--survivor'
        camp_label = '追捕' if camp == 'hunter' else '逃生'
        base, _ = _split_role_name(item['name'])
        deltas_html.append(f"""
        <div class="delta-card {camp_cls}">
          <img class="delta-portrait" src="{_esc(item['avatar_uri'])}" alt="" />
          <div class="delta-info">
            <div class="delta-role">{camp_label} · {_esc(base)}</div>
            <div class="delta-value-row">
              <span class="delta-big">{_esc(item['direction'])} {_esc(item['change_pp'])}</span>
              <span class="delta-unit">pp</span>
            </div>
            <div class="delta-transition">{_esc(item['previous_rate'])}% → {_esc(item['current_rate'])}%</div>
          </div>
        </div>""")

    gu = data['game_update']
    notes = data['editorial_notes']
    note_lines = ''.join(f'<div class="notes-line">{_esc(line)}</div>' for line in notes['lines'])

    body_html = f"""
    <div class="glass-card briefing-section">
      <div class="section-label-row">
        <div class="section-tag section-tag--hunter">本周数据主要变化</div>
        <div class="section-sub num">{_esc(data['comparison_subtitle'])} · {_esc(data['sample_text'])}</div>
      </div>
      <div class="delta-grid">{''.join(deltas_html)}</div>
    </div>

    <div class="glass-card briefing-section">
      <div class="section-label-row">
        <div class="section-tag section-tag--survivor">游戏更新动态</div>
        <div class="section-sub">{_esc(gu['source_label'])}</div>
      </div>
      <div class="update-split">
        <div class="update-text">
          <div class="update-headline">{_esc(gu['headline'])}</div>
          <div class="update-date-row">
            <span class="update-date-big">{_esc(gu['release_date_label'])}</span>
            <span class="update-status-pill">{_esc(gu['release_status_label'])}</span>
          </div>
          <div class="update-detail">{_esc(gu['detail'])}</div>
          <div class="update-source">官方预告已公开，新追捕者即将登陆巅峰战局</div>
        </div>
        <div class="update-media-frame">
          <div class="update-img-box">
            <img src="{_esc(gu['visual_uri'])}" alt="" />
          </div>
          <div class="update-caption">{_esc(gu['caption'])}</div>
        </div>
      </div>
    </div>

    <div class="glass-card briefing-section">
      <div class="section-label-row">
        <div class="section-tag">本期新增 · 编辑手记</div>
        <div class="section-sub">WEEKLY EDITION NOTES</div>
      </div>
      <div class="notes-split">
        <div class="notes-lines">{note_lines}</div>
        <img class="notes-art" src="{_esc(notes['visual_uri'])}" alt="" />
      </div>
    </div>
    """
    return _chrome_page(
        css_href=css_href,
        page_title='02 本周信息速览',
        page_class='page--standard',
        bg_uri=data['bg_uri'],
        kicker='逃出惊魂夜 · 每周简报',
        date_text=data['date_text'],
        title='本周信息速览',
        subtitle='快照变动焦点、官方角色前瞻与本期新增模块',
        scope_pill='WEEKLY BRIEFING',
        body_html=body_html,
        footer_note=_esc(data['footer_note']),
        page_index=2,
    )


# ---------------------------------------------------------------------------
# 03 & 08. 12-Role Ranking Page (Hunter Pick Rate / Board Hunter Usage)
# ---------------------------------------------------------------------------
def _stat_strip_html(stats: list[dict[str, Any]], compact: bool = False) -> str:
    cls = 'glass-card stat-strip stat-strip--compact' if compact else 'glass-card stat-strip'
    cells = []
    for item in stats:
        v_cls = f"stat-value stat-value--{item['variant']}" if item.get('variant') else 'stat-value'
        cells.append(f"""
        <div class="stat-cell">
          <div class="{v_cls}">{_esc(item['value'])}</div>
          <div class="stat-label">{_esc(item['label'])}</div>
        </div>""")
    return f'<div class="{cls}">{"".join(cells)}</div>'


def render_ranking_12_page(data: dict[str, Any], css_href: str) -> str:
    camp = data['camp']
    camp_cls = 'is-hunter' if camp == 'hunter' else 'is-survivor'
    roles = data['roles']
    max_rate = max((float(r['rate_num']) for r in roles), default=1.0) or 1.0

    rows_html = []
    for r in roles:
        rank = int(r['rank'])
        top_cls = 'rank-row--top' if rank <= 3 else ''
        bar_pct = max(3.5, min(100.0, (float(r['rate_num']) / max_rate) * 100.0))
        base, alias = _split_role_name(r['name'])
        alias_html = f'<span class="role-alias">{_esc(alias)}</span>' if alias else ''
        prop_html = f'<img class="role-prop" src="{_esc(r["prop_uri"])}" alt="" />' if r.get('prop_uri') else ''
        rows_html.append(f"""
        <div class="rank-row {camp_cls} {top_cls}">
          <div class="rank-bar" style="width: {bar_pct:.1f}%;"></div>
          <div class="rank-idx">{rank:02d}</div>
          <div class="role-cell">
            <div class="role-avatar-ring"><img class="role-avatar" src="{_esc(r['avatar_uri'])}" alt="" /></div>
            <div class="role-name-wrap">
              <span class="role-name">{_esc(base)}</span>
              {alias_html}
            </div>
            {prop_html}
          </div>
          <div class="rank-picks">{_esc(r['picks_fmt'])}</div>
          <div class="rank-rate">{_esc(r['rate_str'])}%</div>
        </div>""")

    body_html = f"""
    {_stat_strip_html(data['stats'])}
    <div class="glass-card rank-card">
      <div class="rank-table-head">
        <span>名次</span>
        <span>角色</span>
        <span class="col-right">{_esc(data.get('col_count', '人次'))}</span>
        <span class="col-right">{_esc(data.get('col_rate', '出场率'))}</span>
      </div>
      <div class="rank-list">{''.join(rows_html)}</div>
    </div>
    """
    return _chrome_page(
        css_href=css_href,
        page_title=data['title'],
        page_class='page--standard',
        bg_uri=data['bg_uri'],
        kicker=data['kicker'],
        kicker_variant=camp,
        date_text=data['date_text'],
        title=data['title'],
        subtitle=data['subtitle'],
        scope_pill=data.get('scope_pill', ''),
        scope_variant=camp,
        podium_avatars=[r['avatar_uri'] for r in roles[:3]],
        body_html=body_html,
        footer_note=_esc(data.get('footer_note', '')),
        page_index=data['page_index'],
    )


# ---------------------------------------------------------------------------
# 04 & 09. 22-Role Tiered Ranking Page (Top 8 Hero Rows + Ranks 9-22 2-Col Grid)
# ---------------------------------------------------------------------------
def render_ranking_22_page(data: dict[str, Any], css_href: str) -> str:
    camp = data['camp']
    camp_cls = 'is-hunter' if camp == 'hunter' else 'is-survivor'
    roles = data['roles']
    max_rate = max((float(r['rate_num']) for r in roles), default=1.0) or 1.0

    top_n = 8
    top_roles = roles[:top_n]
    tail_roles = roles[top_n:]

    top_rows_html = []
    for r in top_roles:
        rank = int(r['rank'])
        top_cls = 'rank-row--top' if rank <= 3 else ''
        bar_pct = max(4.0, min(100.0, (float(r['rate_num']) / max_rate) * 100.0))
        base, alias = _split_role_name(r['name'])
        alias_html = f'<span class="role-alias">{_esc(alias)}</span>' if alias else ''
        prop_html = f'<img class="role-prop" src="{_esc(r["prop_uri"])}" alt="" />' if r.get('prop_uri') else ''
        top_rows_html.append(f"""
        <div class="rank-row {camp_cls} {top_cls}">
          <div class="rank-bar" style="width: {bar_pct:.1f}%;"></div>
          <div class="rank-idx">{rank:02d}</div>
          <div class="role-cell">
            <div class="role-avatar-ring"><img class="role-avatar" src="{_esc(r['avatar_uri'])}" alt="" /></div>
            <div class="role-name-wrap">
              <span class="role-name">{_esc(base)}</span>
              {alias_html}
            </div>
            {prop_html}
          </div>
          <div class="rank-picks">{_esc(r['picks_fmt'])}</div>
          <div class="rank-rate">{_esc(r['rate_str'])}%</div>
        </div>""")

    tail_max = max((float(r['rate_num']) for r in tail_roles), default=1.0) or 1.0
    compact_items_html = []
    for r in tail_roles:
        rank = int(r['rank'])
        bar_pct = max(3.0, min(100.0, (float(r['rate_num']) / tail_max) * 100.0))
        base, alias = _split_role_name(r['name'])
        alias_html = f'<span class="compact-alias">{_esc(alias)}</span>' if alias else ''
        compact_items_html.append(f"""
        <div class="compact-role-item">
          <div class="compact-role-bar" style="width: {bar_pct:.1f}%;"></div>
          <div class="compact-role-left">
            <span class="compact-idx">{rank:02d}</span>
            <img class="compact-avatar" src="{_esc(r['avatar_uri'])}" alt="" />
            <span class="compact-name">{_esc(base)}{alias_html}</span>
          </div>
          <div class="compact-right">
            <span class="compact-picks">{_esc(r['picks_fmt'])}</span>
            <span class="compact-rate">{_esc(r['rate_str'])}%</span>
          </div>
        </div>""")

    tail_block = ''
    if tail_roles:
        first_rank = int(tail_roles[0]['rank'])
        last_rank = int(tail_roles[-1]['rank'])
        tail_range = f'{first_rank:02d} – {last_rank:02d}'
        tail_block = f"""
        <div class="tier-divider"><span>其余出场角色 · 第 {tail_range} 名（双列紧凑视图）</span></div>
        <div class="tier-compact-grid">{''.join(compact_items_html)}</div>
        """

    body_html = f"""
    {_stat_strip_html(data['stats'], compact=True)}
    <div class="glass-card survivor-tiered-card">
      <div class="rank-table-head">
        <span>名次</span>
        <span>主力梯队（TOP {top_n}）</span>
        <span class="col-right">{_esc(data.get('col_count', '人次'))}</span>
        <span class="col-right">{_esc(data.get('col_rate', '出场率'))}</span>
      </div>
      <div class="tier-top-list">{''.join(top_rows_html)}</div>
      {tail_block}
    </div>
    """
    return _chrome_page(
        css_href=css_href,
        page_title=data['title'],
        page_class='page--standard',
        bg_uri=data['bg_uri'],
        kicker=data['kicker'],
        kicker_variant=camp,
        date_text=data['date_text'],
        title=data['title'],
        subtitle=data['subtitle'],
        scope_pill=data.get('scope_pill', ''),
        scope_variant=camp,
        podium_avatars=[r['avatar_uri'] for r in roles[:3]],
        body_html=body_html,
        footer_note=_esc(data.get('footer_note', '')),
        page_index=data['page_index'],
    )


# ---------------------------------------------------------------------------
# 05. Hunter Popular Pairs Page
# ---------------------------------------------------------------------------
def render_pairs_page(data: dict[str, Any], css_href: str) -> str:
    pairs = data['pairs']
    max_rate = max((float(p['rate_num']) for p in pairs), default=25.0) or 25.0

    cards = []
    for p in pairs:
        rank = int(p['rank'])
        r1_cls = 'pair-card--rank1' if rank == 1 else ''
        n1, a1 = _split_role_name(p['names'][0])
        n2, a2 = _split_role_name(p['names'][1])
        bar_w = max(12.0, min(100.0, (float(p['rate_num']) / max_rate) * 100.0))
        props_html = ''.join(
            f'<img src="{_esc(u)}" alt="" />' for u in p.get('prop_uris', []) if u
        )
        cards.append(f"""
        <div class="glass-card pair-card {r1_cls}">
          <div class="pair-prop-watermark">{props_html}</div>
          <div class="pair-left">
            <div class="pair-rank-badge">TOP {rank:02d}</div>
            <div class="pair-avatars">
              <div class="pair-medallion"><img src="{_esc(p['avatar_uris'][0])}" alt="" /></div>
              <span class="pair-plus">&amp;</span>
              <div class="pair-medallion"><img src="{_esc(p['avatar_uris'][1])}" alt="" /></div>
            </div>
          </div>
          <div class="pair-right">
            <div class="pair-names">{_esc(n1)} + {_esc(n2)}</div>
            <div class="pair-aliases">{_esc(a1)} + {_esc(a2)}</div>
            <div class="pair-metrics-row">
              <div class="pair-count-group">
                <span class="pair-count-num">{_esc(p['matches_fmt'])}</span>
                <span class="pair-count-unit">场</span>
              </div>
              <div class="pair-share-group">
                <span class="pair-share-label">组合占比</span>
                <span class="pair-share-num">{_esc(p['rate_str'])}%</span>
              </div>
            </div>
            <div class="pair-bar-track">
              <div class="pair-bar-fill" style="width: {bar_w:.1f}%;"></div>
            </div>
          </div>
        </div>""")

    body_html = f"""
    <div class="pairs-stack">{''.join(cards)}</div>
    <div class="glass-card pair-summary-banner">
      <span class="pair-summary-main">{_esc(data['sample_matches_fmt'])} 场有效对局 · 每场只计一组搭档</span>
      <span class="pair-summary-sub">组合不分前后 · 占比 = 组合场次 ÷ 有效对局数</span>
    </div>
    """
    return _chrome_page(
        css_href=css_href,
        page_title='05 追捕热门搭档',
        page_class='page--standard',
        bg_uri=data['bg_uri'],
        kicker='逃出惊魂夜 · 巅峰战局',
        kicker_variant='hunter',
        date_text=data['date_text'],
        title='追捕热门搭档',
        subtitle='同场追捕组合 · 本周出场次数 TOP 3',
        scope_pill='DUO SYNERGY',
        scope_variant='hunter',
        body_html=body_html,
        footer_note='注：按本周去重后的有效巅峰 2v8 对局统计，两名追捕者组成无序对。',
        page_index=5,
    )


# ---------------------------------------------------------------------------
# 06. Survivor Performance Leaders (2x2)
# ---------------------------------------------------------------------------
def render_survivor_perf_page(data: dict[str, Any], css_href: str) -> str:
    cards = []
    for m in data['cards']:
        base, alias = _split_role_name(m['name'])
        display_name = f'{base} · {alias}' if alias else base
        prop_html = f'<img class="perf-prop-badge" src="{_esc(m["prop_uri"])}" alt="" />' if m.get('prop_uri') else ''
        cards.append(f"""
        <div class="glass-card perf-card perf-card--survivor">
          <div class="perf-card-head">
            <div class="perf-metric-title">{_esc(m['title'])}</div>
            {prop_html}
          </div>
          <div class="perf-center-row">
            <div class="perf-spotlight"><img src="{_esc(m['avatar_uri'])}" alt="" /></div>
            <div class="perf-number-block">
              <div class="perf-big-num">{_esc(m['average'])}</div>
              <div class="perf-unit">{_esc(m['unit'])}</div>
            </div>
          </div>
          <div class="perf-card-foot">
            <div class="perf-role-name">{_esc(display_name)}</div>
            <div class="perf-sample">样本 {_esc(m['sample_fmt'])} 人次</div>
          </div>
        </div>""")

    body_html = f"""
    <div class="perf-grid-4">{''.join(cards)}</div>
    <div class="glass-card threshold-banner threshold-banner--survivor">
      <span>入榜门槛：每个角色单项有效记录满</span>
      <strong>{_esc(data['min_picks'])}</strong>
      <span>人次才参评</span>
    </div>
    """
    return _chrome_page(
        css_href=css_href,
        page_title='06 榜前逃生表现之最',
        page_class='page--standard',
        bg_uri=data['bg_uri'],
        kicker='逃出惊魂夜 · 巅峰战局',
        kicker_variant='survivor',
        date_text=data['date_text'],
        title='榜前逃生表现之最',
        subtitle=f'本周榜前本人本阵营 · {_esc(data["sample_picks_fmt"])} 人次有完整字段',
        scope_pill='SURVIVOR MVP',
        scope_variant='survivor',
        body_html=body_html,
        footer_note='牵制单位待确认，控制按眩晕计数；均值含零，缺失不补零。',
        page_index=6,
    )


# ---------------------------------------------------------------------------
# 07. Hunter Performance Leaders (2 Tall Columns)
# ---------------------------------------------------------------------------
def render_hunter_perf_page(data: dict[str, Any], css_href: str) -> str:
    cards = []
    for m in data['cards']:
        base, alias = _split_role_name(m['name'])
        display_name = f'{base} · {alias}' if alias else base
        prop_html = f'<img class="perf-prop-badge" src="{_esc(m["prop_uri"])}" alt="" />' if m.get('prop_uri') else ''
        runners = []
        for ru in m.get('runners', []):
            r_base, r_alias = _split_role_name(ru['name'])
            label = r_alias or r_base
            runners.append(f"""
            <div class="runnerup-row">
              <span><span class="runnerup-rank">{int(ru['rank']):02d}</span>{_esc(label)}</span>
              <span><span class="runnerup-val">{_esc(ru['average'])}</span> · {_esc(ru['sample_fmt'])}人次</span>
            </div>""")
        cards.append(f"""
        <div class="glass-card hunter-perf-card perf-card--hunter">
          <div class="hunter-perf-top">
            <div class="perf-metric-title">{_esc(m['title'])}</div>
            {prop_html}
          </div>
          <div class="hunter-spotlight"><img src="{_esc(m['avatar_uri'])}" alt="" /></div>
          <div>
            <div class="hunter-perf-role">{_esc(display_name)}</div>
            <div class="hunter-perf-score">{_esc(m['average'])}</div>
            <div class="hunter-perf-meta">
              <div>{_esc(m['unit'])}</div>
              <div class="num">样本 {_esc(m['sample_fmt'])} 人次 · {_esc(m['total_label'])} {_esc(m['total_fmt'])} 次</div>
            </div>
          </div>
          <div class="runnerup-box">{''.join(runners)}</div>
        </div>""")

    body_html = f"""
    <div class="perf-grid-2">{''.join(cards)}</div>
    <div class="glass-card threshold-banner threshold-banner--hunter">
      <span>入榜门槛：每个角色单项有效记录满</span>
      <strong>{_esc(data['min_picks'])}</strong>
      <span>人次才参评</span>
    </div>
    """
    return _chrome_page(
        css_href=css_href,
        page_title='07 榜前追捕表现之最',
        page_class='page--standard',
        bg_uri=data['bg_uri'],
        kicker='逃出惊魂夜 · 巅峰战局',
        kicker_variant='hunter',
        date_text=data['date_text'],
        title='榜前追捕表现之最',
        subtitle=f'本周榜前本人本阵营 · {_esc(data["sample_picks_fmt"])} 人次有完整字段',
        scope_pill='HUNTER MVP',
        scope_variant='hunter',
        body_html=body_html,
        footer_note='均值含零，缺失不补零；同一逃生者重复击倒会累计。',
        page_index=7,
    )


# ---------------------------------------------------------------------------
# 10. Overall Map Win Rate Page
# ---------------------------------------------------------------------------
def _winrate_panel_html(hw: dict[str, Any], dr: dict[str, Any], ew: dict[str, Any]) -> str:
    return f"""
    <div class="glass-card winrate-card">
      <div class="winrate-cols">
        <div class="winrate-col">
          <div class="winrate-label winrate-label--hunter">追捕胜</div>
          <div class="winrate-pct winrate-pct--hunter">{_esc(hw['percent'])}%</div>
          <div class="winrate-games">{_esc(hw['count_fmt'])} 场</div>
        </div>
        <div class="winrate-col">
          <div class="winrate-label winrate-label--draw">平局</div>
          <div class="winrate-pct winrate-pct--draw">{_esc(dr['percent'])}%</div>
          <div class="winrate-games">{_esc(dr['count_fmt'])} 场</div>
        </div>
        <div class="winrate-col">
          <div class="winrate-label winrate-label--survivor">逃生胜</div>
          <div class="winrate-pct winrate-pct--survivor">{_esc(ew['percent'])}%</div>
          <div class="winrate-games">{_esc(ew['count_fmt'])} 场</div>
        </div>
      </div>
      <div class="winbar-wrap">
        <div class="winbar-track">
          <div class="winbar-seg-hunter" style="width: {float(hw['percent']):.2f}%;"></div>
          <div class="winbar-seg-draw" style="width: {float(dr['percent']):.2f}%;"></div>
          <div class="winbar-seg-survivor" style="width: {float(ew['percent']):.2f}%;"></div>
        </div>
        <div class="winbar-axis"></div>
        <div class="winbar-axis-label">50% 平衡轴</div>
      </div>
    </div>
    """


def render_map_overall_page(data: dict[str, Any], css_href: str) -> str:
    mini_cards = []
    for m in data['maps']:
        mini_cards.append(f"""
        <div class="glass-card map-mini-card">
          <div class="map-mini-top">
            <span class="map-mini-name">{_esc(m['name'])}</span>
            <span class="map-mini-games">{_esc(m['games_fmt'])} 场</span>
          </div>
          <div class="map-mini-bar">
            <div class="winbar-seg-hunter" style="width: {float(m['hunter_pct']):.2f}%;"></div>
            <div class="winbar-seg-draw" style="width: {float(m['draw_pct']):.2f}%;"></div>
            <div class="winbar-seg-survivor" style="width: {float(m['escape_pct']):.2f}%;"></div>
          </div>
          <div class="map-mini-rates">
            <span style="color: var(--hunter);">追 {_esc(m['hunter_pct'])}%</span>
            <span style="color: var(--draw);">平 {_esc(m['draw_pct'])}%</span>
            <span style="color: var(--survivor);">逃 {_esc(m['escape_pct'])}%</span>
          </div>
        </div>""")

    body_html = f"""
    {_winrate_panel_html(data['hunter_win'], data['draw'], data['escape_win'])}

    <div class="glass-card overall-lead-card">
      <div class="overall-lead-main">
        {_esc(data['lead_prefix'])} <span class="num">{_esc(data['lead_games_fmt'])}</span> 场
      </div>
      <div class="overall-lead-sub">双方胜率相差 <span class="num">{_esc(data['lead_pp'])}</span> 个百分点</div>
    </div>

    <div class="map-top5-head">
      <div class="map-top5-title">四张地图有效对局分布</div>
      <div class="bias-meta">平均 {_esc(data['average_map_games_fmt'])} 场 / 图</div>
    </div>
    <div class="map-summary-grid">{''.join(mini_cards)}</div>
    """
    return _chrome_page(
        css_href=css_href,
        page_title='10 总体追逃胜率',
        page_class='page--standard',
        bg_uri=data['bg_uri'],
        kicker='逃出惊魂夜 · 地图周报',
        date_text=data['date_text'],
        title='总体追逃胜率',
        subtitle=data['subtitle'],
        scope_pill='MAP OVERVIEW',
        body_html=body_html,
        footer_note=_esc(data['footer_note']),
        page_index=10,
    )


# ---------------------------------------------------------------------------
# 11-14. Single Map Detail Page (Win Rate + Top 5 Board Hunter Picks)
# ---------------------------------------------------------------------------
def render_map_detail_page(data: dict[str, Any], css_href: str) -> str:
    roles = data['roles']
    max_rate = max((float(r['rate_num']) for r in roles), default=1.0) or 1.0
    rows = []
    for r in roles:
        rank = int(r['rank'])
        top_cls = 'rank-row--top' if rank <= 3 else ''
        bar_w = max(6.0, min(100.0, (float(r['rate_num']) / max_rate) * 100.0))
        base, alias = _split_role_name(r['name'])
        alias_html = f'<span class="role-alias">{_esc(alias)}</span>' if alias else ''
        rows.append(f"""
        <div class="rank-row is-hunter {top_cls}">
          <div class="rank-bar" style="width: {bar_w:.1f}%;"></div>
          <div class="rank-idx">{rank:02d}</div>
          <div class="role-cell">
            <div class="role-avatar-ring"><img class="role-avatar" src="{_esc(r['avatar_uri'])}" alt="" /></div>
            <div class="role-name-wrap">
              <span class="role-name">{_esc(base)}</span>
              {alias_html}
            </div>
          </div>
          <div class="rank-picks">{_esc(r['picks_fmt'])}</div>
          <div class="rank-rate">{_esc(r['rate_str'])}%</div>
        </div>""")

    bias_cls = 'bias-pill--hunter' if data['bias_side'] == 'hunter' else 'bias-pill--survivor'
    body_html = f"""
    {_winrate_panel_html(data['hunter_win'], data['draw'], data['escape_win'])}

    <div class="bias-row">
      <div class="bias-pill {bias_cls}">{_esc(data['bias_badge'])}</div>
      <div class="bias-meta">{_esc(data['sample_meta'])}</div>
    </div>

    <div class="map-top5-head">
      <div class="map-top5-title">榜前追捕选角前五</div>
      <div class="bias-meta">按本图榜前选角总次数占比</div>
    </div>

    <div class="glass-card map-top5-card">
      <div class="rank-table-head">
        <span>名次</span>
        <span>追捕角色</span>
        <span class="col-right">选用次数</span>
        <span class="col-right">选用占比</span>
      </div>
      <div class="rank-list">{''.join(rows)}</div>
    </div>
    """
    return _chrome_page(
        css_href=css_href,
        page_title=data['name'],
        page_class='page--map',
        bg_uri=data['bg_uri'],
        kicker='逃出惊魂夜 · 地图周报',
        date_text=data['date_text'],
        title=data['name'],
        subtitle=data['subtitle'],
        scope_pill=f'MAP {data["page_index"] - 10:02d} / 04',
        body_html=body_html,
        footer_note=_esc(data['footer_note']),
        page_index=data['page_index'],
    )


# ---------------------------------------------------------------------------
# 15. Methodology Page
# ---------------------------------------------------------------------------
def render_methodology_page(data: dict[str, Any], css_href: str) -> str:
    cards = []
    for idx, sec in enumerate(data['sections'], start=1):
        lines_html = '<br />'.join(sec['lines_html'])
        cards.append(f"""
        <div class="glass-card method-card">
          <div class="method-num">{idx:02d}</div>
          <div class="method-content">
            <div class="method-title">{_esc(sec['title'])}</div>
            <div class="method-lines">{lines_html}</div>
          </div>
        </div>""")

    body_html = f"""
    <div class="method-stack">{''.join(cards)}</div>
    <div class="glass-card method-callout">
      <div>{_esc(data['footnote_1'])}</div>
      <div><strong>{_esc(data['footnote_2'])}</strong></div>
    </div>
    """
    return _chrome_page(
        css_href=css_href,
        page_title='15 本周统计口径',
        page_class='page--standard',
        bg_uri=data['bg_uri'],
        kicker='逃出惊魂夜 · 周报口径',
        date_text=data['date_text'],
        title='本周统计口径',
        subtitle='采集范围、去重原则、入榜门槛与地图胜率计算说明',
        scope_pill='METHODOLOGY',
        body_html=body_html,
        footer_note='本报告全部指标均基于公开可复核的去重样本自动生成，不含人工估数。',
        page_index=15,
    )
