"""Render the archived 15-page weekly report with its HTML templates."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

if __package__:
    from .weekly_html import templates
else:
    from weekly_html import templates


ROOT = Path(__file__).resolve().parents[1]
ISSUE_ROOT = ROOT / "outputs/weekly_images/2026-11-20"
DEFAULT_SOURCE = ROOT / "outputs/周报成品/第02期_2026-11-20/图片数据与口径.json"
DEFAULT_OUTPUT = ISSUE_ROOT / "20261120_123210_周报十五图_HTML重绘"
SIZE = (1080, 1440)
SAFE_BOX = (64, 140, 900, 1216)
OVERFLOW_TOLERANCE = 2
PAGE_COUNT = 15
OVERVIEW_NAME = "周报十五图总览.jpg"
SAFE_PREVIEW_NAME = "安全区域校对.jpg"
REPORT_NAME = "render_report.json"

BROWSER_PATHS = (
    ("Chrome", Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")),
    ("Chrome", Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe")),
    ("Edge", Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")),
    ("Edge", Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")),
)
CAMPS = {"hunter": "追捕", "survivor": "逃生"}
OUTCOMES = ("hunter_win", "draw", "escape_win")
SURVIVOR_METRICS = {
    "charge": "平均充能最多",
    "kite": "平均牵制最多",
    "rescue": "平均救援最多",
    "control": "平均控制最多",
}
HUNTER_METRICS = {
    "hit": ("平均命中最多", "累计命中"),
    "knockdown": ("平均击倒最多", "累计击倒"),
}


class Assets:
    def __init__(self, root: Path = ROOT):
        self.root = root.resolve()
        self.avatar_dir = self.root / "collector/data/poster_assets"
        self.prop_dir = self.root / "collector/data/role_frame_assets"
        self.roles = json.loads((self.avatar_dir / "avatars.json").read_text(encoding="utf-8"))["roles"]

    def uri(self, file: str | Path) -> str:
        path = (self.root / file).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"素材不存在：{path}")
        return path.as_uri()

    def avatar(self, camp: str, hero_id: int) -> str:
        key = f"{camp}:{hero_id}"
        return self.uri(self.avatar_dir / self.roles[key]["icon"])

    def prop(self, camp: str, hero_id: int) -> str:
        path = self.prop_dir / f"{camp}_{hero_id}.png"
        return self.uri(path) if path.is_file() else ""


@dataclass(frozen=True)
class WeeklyPage:
    name: str
    renderer: Callable[[dict[str, Any], str], str]
    data: dict[str, Any]
    expected_text: dict[str, list[str]]

    def html(self, css_uri: str) -> str:
        return self.renderer(self.data, css_uri)


def two_decimals(value: str | int | Decimal) -> str:
    return format(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), ".2f")


def ranked_roles(roles, camp, rate_key, assets):
    return [
        {
            "rank": row["rank"],
            "hero_id": row["hero_id"],
            "name": row["name"],
            "picks_fmt": f"{row['picks']:,}",
            "rate_num": float(row[rate_key]),
            "rate_str": two_decimals(row[rate_key]),
            "avatar_uri": assets.avatar(camp, row["hero_id"]),
            "prop_uri": assets.prop(camp, row["hero_id"]),
        }
        for row in roles
    ]


def ranking_data(summary, camp, page_index, assets, *, board=False):
    label = CAMPS[camp]
    if board:
        side = summary["board_usage"][camp]
        roles = [row for row in side["roles"] if row["picks"] > 0]
        zero_ids = set(side.get("zero_sample_role_ids", ()))
        zero_ids.update(row["hero_id"] for row in side["roles"] if row["picks"] == 0)
        zero_note = f"另有 {len(zero_ids)} 个角色为 0 样本。" if zero_ids else ""
        title = f"榜前{label}角色使用量"
        subtitle = "本周榜前 · 本人本阵营 · 玩家+对局去重 · 1场即计"
        rate_key = "usage_rate_percent"
        stats = (
            ("本周上榜人数", side["board_players"]),
            ("有效样本人数", side["players_with_samples"]),
            ("本人有效出场次数", side["sample_picks"]),
        )
        footer = f"使用占比按本人本阵营有效出场总次数计算。{zero_note}"
        columns = {"col_count": "使用次数", "col_rate": "使用占比"}
        scope = "榜前本人样本"
    else:
        side = summary["sides"][camp]
        roles = side["roles"]
        title = f"{label}巅峰榜"
        subtitle = "2v8 · 本周全场出场率"
        rate_key = "pick_rate_percent"
        stats = (
            ("有效对局", summary["match_count"]),
            ("阵营出场人次", side["sample_picks"]),
            ("有样本角色", sum(row["picks"] > 0 for row in roles)),
        )
        footer = "出场率按阵营出场人次计算，计入全部有效对局的参赛者。"
        columns = {}
        scope = "本周去重样本"
    return {
        "camp": camp,
        "page_index": page_index,
        "title": title,
        "subtitle": subtitle,
        "kicker": "逃出惊魂夜 · 巅峰战局",
        "scope_pill": scope,
        "footer_note": footer,
        "stats": [
            {"label": name, "value": f"{value:,}", "variant": variant}
            for (name, value), variant in zip(stats, ("gold", camp, ""), strict=True)
        ],
        "roles": ranked_roles(roles, camp, rate_key, assets),
        **columns,
    }


def briefing_data(briefing, assets):
    comparison = briefing["data_comparison"]
    baseline, current = (
        datetime.strptime(comparison[f"{key}_run_id"], "%Y%m%d_%H%M%S").strftime("%m.%d")
        for key in ("baseline", "current")
    )
    changes = []
    for row in comparison["selected_changes"]:
        change = Decimal(str(row["change_pp"]))
        changes.append({
            "camp": row["camp"],
            "name": row["name"],
            "avatar_uri": assets.avatar(row["camp"], row["hero_id"]),
            "direction": "↑" if change > 0 else "↓" if change < 0 else "→",
            "change_pp": two_decimals(abs(change)),
            "previous_rate": two_decimals(row["previous_rate_percent"]),
            "current_rate": two_decimals(row["current_rate_percent"]),
        })
    update = briefing["game_updates"]
    editorial = briefing["personal"]
    return {
        "changes": changes,
        "comparison_subtitle": f"{baseline} → {current} 采集快照对比",
        "sample_text": f"有效对局 {comparison['baseline_matches']:,} → {comparison['current_matches']:,} 场",
        "footer_note": f"变动对比取自 {baseline} 与 {current} 两次完整单批快照的全场有效对局出场率。",
        "game_update": {
            **{key: update[key] for key in ("source_label", "headline", "release_date_label",
                                            "release_status_label", "detail")},
            "visual_uri": assets.uri(update["visual"]["file"]),
            "caption": update["visual"]["caption"],
        },
        "editorial_notes": {"lines": editorial["lines"], "visual_uri": assets.uri(editorial["visual"]["file"])},
    }


def pairs_data(source, assets):
    return {
        "sample_matches_fmt": f"{source['sample_matches']:,}",
        "pairs": [
            {
                "rank": row["rank"],
                "names": row["names"],
                "matches_fmt": f"{row['matches']:,}",
                "rate_num": float(row["match_rate_percent"]),
                "rate_str": two_decimals(row["match_rate_percent"]),
                "avatar_uris": [assets.avatar("hunter", hero) for hero in row["hero_ids"]],
                "prop_uris": [assets.prop("hunter", hero) for hero in row["hero_ids"]],
            }
            for row in source["pairs"][:3]
        ],
    }


def performance_data(source, camp, min_picks, assets):
    titles = SURVIVOR_METRICS.items() if camp == "survivor" else (
        (key, labels[0]) for key, labels in HUNTER_METRICS.items()
    )
    cards = []
    for key, title in titles:
        metric = source["metrics"][key]
        leader = metric["leader"]
        if leader is None:
            raise ValueError(f"{camp}.{key} 没有达到单项样本门槛的角色")
        card = {
            "title": title,
            "name": leader["name"],
            "hero_id": leader["hero_id"],
            "average": two_decimals(leader["average"]),
            "unit": metric["unit"],
            "sample_fmt": f"{leader['observed_picks']:,}",
            "avatar_uri": assets.avatar(camp, leader["hero_id"]),
            "prop_uri": assets.prop(camp, leader["hero_id"]),
        }
        if camp == "hunter":
            runners = [row for row in metric["roles"] if row["rank"] in (2, 3)]
            card.update(
                total_fmt=f"{leader['total']:,}",
                total_label=HUNTER_METRICS[key][1],
                runners=[
                    {"rank": row["rank"], "name": row["name"], "average": two_decimals(row["average"]),
                     "sample_fmt": f"{row['observed_picks']:,}"}
                    for row in sorted(runners, key=lambda row: row["rank"])
                ],
            )
        cards.append(card)
    return {"cards": cards, "min_picks": min_picks, "sample_picks_fmt": f"{source['full_field_picks']:,}"}


def win_rates(row):
    return {
        outcome: {"count_fmt": f"{row[outcome]['count']:,}", "percent": two_decimals(row[outcome]["percent"])}
        for outcome in OUTCOMES
    }


def map_overall_data(chapter):
    overall = chapter["overall"]
    maps = chapter["maps"]
    games = overall["games"]
    lead = overall["hunter_win"]["count"] - overall["escape_win"]["count"]
    rate_difference = Decimal(abs(lead)) * 100 / games if games else Decimal(0)
    average = (Decimal(sum(row["games"] for row in maps)) / len(maps)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return {
        **win_rates(overall),
        "subtitle": f"本周巅峰 2v8 · {games:,} 场有效对局",
        "footer_note": chapter["outcome_definition"],
        "lead_prefix": "追捕多赢" if lead > 0 else "逃生多赢" if lead < 0 else "双方胜场相差",
        "lead_games_fmt": f"{abs(lead):,}",
        "lead_pp": two_decimals(rate_difference),
        "average_map_games_fmt": f"{average:,}",
        "maps": [
            {
                "name": row["name"],
                "games_fmt": f"{row['games']:,}",
                "hunter_pct": two_decimals(row["hunter_win"]["percent"]),
                "draw_pct": two_decimals(row["draw"]["percent"]),
                "escape_pct": two_decimals(row["escape_win"]["percent"]),
            }
            for row in maps
        ],
    }


def map_detail_data(row, overall, top_each, page_index, assets):
    diff = Decimal(str(row["hunter_win"]["percent"])) - Decimal(str(overall["hunter_win"]["percent"]))
    if diff < 0:
        side = "survivor"
        bias = f"▼ 逃生优势图 · 追捕胜率低于总均 {two_decimals(abs(diff))} pp"
    elif diff < 1:
        side = "hunter"
        bias = f"≈ 接近总均 · 追捕胜率偏差 +{two_decimals(abs(diff))} pp"
    else:
        side = "hunter"
        bias = f"▲ 追捕优势图 · 追捕胜率高于总均 +{two_decimals(diff)} pp"
    return {
        **win_rates(row),
        "name": row["name"],
        "bg_uri": assets.uri(f"素材/周报地图背景/{row['name']}.png"),
        "page_index": page_index,
        "subtitle": f"巅峰 2v8 · 本图 {row['games']:,} 场有效对局",
        "bias_side": side,
        "bias_badge": bias,
        "sample_meta": f"本图 {row['hunter_picks']:,} 次榜前追捕选角",
        "roles": ranked_roles(row["hunter_roles"][:5], "hunter", "percent", assets),
        "footer_note": f"只计当批追捕榜前 {top_each:,} 名本人的公开战绩，占比按本图榜前选角总次数计算。",
    }


def methodology_data(summary, min_picks):
    start, end, first, last = (
        datetime.fromisoformat(summary[key])
        for key in ("collection_started_at", "collected_at", "battle_time_min", "battle_time_max")
    )
    usage = summary["board_usage"]
    metrics = summary["supplemental_statistics"]

    def strong(value: str | int) -> str:
        text = f"{value:,}" if isinstance(value, int) else value
        return f"<strong>{escape(text)}</strong>"

    coverage = "、".join(
        f"{label} {strong(metrics[camp + '_metrics']['full_field_picks'])}/{strong(usage[camp]['sample_picks'])} 人次"
        for camp, label in CAMPS.items()
    )
    board_picks = "、".join(f"{label} {strong(usage[camp]['sample_picks'])} 人次" for camp, label in CAMPS.items())

    sections = [
        {"title": "采集范围与样本规模", "lines_html": [
            f"{strong(len(summary['source_provenance']))} 批已验收采集，采集于 {strong(f'{start:%m.%d}—{end:%m.%d %H:%M}')}。",
            f"实际样本对局覆盖 {strong(f'{first:%Y.%m.%d}—{last:%Y.%m.%d}')}。",
            f"按对局去重，共 {strong(summary['match_count'])} 场、{strong(summary['participant_picks'])} 人次。",
        ]},
        {"title": "出场率与追捕组合", "lines_html": [
            "出场率＝角色出场人次 ÷ 本阵营出场人次，统计有效局的全体参赛者。",
            "同局重复角色逐人统计，追捕组合每场计一组无序搭档。",
            "仅计已核验的完整真人巅峰 2v8 对局。",
        ]},
        {"title": "榜前表现按单项有效人次评选", "lines_html": [
            f"仅计本人本阵营有数值的记录，单项满 {strong(min_picks)} 人次参评。",
            f"有完整字段的样本 {coverage}。",
            "均值计入零值，缺失值不计入。牵制单位待核实。",
        ]},
        {"title": "榜前使用量与地图统计", "lines_html": [
            f"逐批取当时两榜前 {strong(summary['top_each'])} 本人本阵营战绩，按玩家与对局去重。",
            f"使用量一场即计。本周累计 {board_picks}。",
            "胜率按有效局计算，地图选角占比的分母为本图榜前追捕有效选角总次数。",
        ]},
    ]
    return {
        "sections": sections,
        "footnote_1": " ".join(summary.get("limitations", [])),
        "footnote_2": summary["date_definition"],
    }


def ranking_text(data):
    roles = data["roles"]
    return {
        ".rank-idx, .compact-idx": [f"{role['rank']:02d}" for role in roles],
        ".rank-picks, .compact-picks": [role["picks_fmt"] for role in roles],
        ".rank-rate, .compact-rate": [f"{role['rate_str']}%" for role in roles],
    }


def win_rate_text(data):
    return {
        ".winrate-pct": [f"{data[outcome]['percent']}%" for outcome in OUTCOMES],
        ".winrate-games": [f"{data[outcome]['count_fmt']} 场" for outcome in OUTCOMES],
    }


def build_pages(summary: dict[str, Any], assets: Assets | None = None) -> list[WeeklyPage]:
    assets = Assets() if assets is None else assets
    snapshot = date.fromisoformat(summary["snapshot_date"])
    names = [entry["name"] for entry in summary["images"]]
    if len(names) != PAGE_COUNT or any(
        not re.fullmatch(rf'{index:02d}_[^<>:"/\\|?*\x00-\x1f]+_{snapshot.isoformat()}\.png', name)
        for index, name in enumerate(names, start=1)
    ):
        raise ValueError("images 必须按页码提供 15 个本期 PNG 文件名")
    chapter = summary["map_chapter"]
    map_names = [f"{index:02d}_{row['name']}_{snapshot.isoformat()}.png"
                 for index, row in enumerate(chapter["maps"], start=11)]
    if map_names != names[10:14]:
        raise ValueError("地图顺序必须与第 11–14 页文件名一致")

    base = {
        "date_text": snapshot.strftime("%Y.%m.%d"),
        "bg_uri": assets.uri("collector/data/poster_decor/night_border_v1.png"),
    }
    pages = []

    def add(renderer, data, checks):
        pages.append(WeeklyPage(names[len(pages)], renderer, {**base, **data}, checks))

    top_hunter = summary["sides"]["hunter"]["roles"][0]
    top_name, _ = templates._split_role_name(top_hunter["name"])
    pills = [
        {"label": "有效样本", "value": f"{summary['match_count']:,} 场"},
        {"label": "新增专题", "value": f"{len(chapter['maps'])} 图胜率"},
        {"label": f"{top_name}登顶", "value": f"{two_decimals(top_hunter['pick_rate_percent'])}%"},
    ]
    add(templates.render_cover_page, {
        "bg_uri": assets.uri(summary["cover_art"]["artwork_file"]),
        "issue_label": summary.get("issue_label", "周报"),
        "pills": pills,
        "bottom_left": f"巅峰 2v8 公开样本 · {len(names)} 页深度数据期刊",
    }, {".cover-pill strong": [pill["value"] for pill in pills]})

    briefing = briefing_data(summary["briefing"], assets)
    add(templates.render_briefing_page, briefing, {
        ".page-body > .briefing-section:first-child .section-sub": [
            f"{briefing['comparison_subtitle']} · {briefing['sample_text']}"
        ],
        ".delta-big": [f"{row['direction']} {row['change_pp']}" for row in briefing["changes"]],
        ".delta-transition": [f"{row['previous_rate']}% → {row['current_rate']}%" for row in briefing["changes"]],
        ".update-date-big": [briefing["game_update"]["release_date_label"]],
        ".footer-note": [briefing["footer_note"]],
    })

    def add_ranking(camp, page_index, *, board=False):
        data = ranking_data(summary, camp, page_index, assets, board=board)
        renderer = templates.render_ranking_12_page if camp == "hunter" else templates.render_ranking_22_page
        checks = ranking_text(data)
        roles = data["roles"]
        if camp == "survivor" and len(roles) > 8:
            checks[".tier-divider span"] = [
                f"其余出场角色 · 第 {roles[8]['rank']:02d} – {roles[-1]['rank']:02d} 名（双列紧凑视图）"
            ]
        add(renderer, data, {
            ".stat-value": [stat["value"] for stat in data["stats"]],
            ".footer-note": [data["footer_note"]],
            **checks,
        })

    add_ranking("hunter", 3)
    add_ranking("survivor", 4)

    supplemental = summary["supplemental_statistics"]
    pairs = pairs_data(supplemental["hunter_pairs"], assets)
    add(templates.render_pairs_page, pairs, {
        ".pair-count-num": [pair["matches_fmt"] for pair in pairs["pairs"]],
        ".pair-share-num": [f"{pair['rate_str']}%" for pair in pairs["pairs"]],
    })

    # Archives created before the threshold was recorded required one observed result.
    min_picks = supplemental.get("minimum_observed_picks", 1)
    survivors = performance_data(supplemental["survivor_metrics"], "survivor", min_picks, assets)
    hunters = performance_data(supplemental["hunter_metrics"], "hunter", min_picks, assets)
    add(templates.render_survivor_perf_page, survivors, {
        ".perf-big-num": [card["average"] for card in survivors["cards"]],
        ".perf-sample": [f"样本 {card['sample_fmt']} 人次" for card in survivors["cards"]],
        ".threshold-banner strong": [str(min_picks)],
    })
    add(templates.render_hunter_perf_page, hunters, {
        ".hunter-perf-score": [card["average"] for card in hunters["cards"]],
        ".hunter-perf-meta .num": [
            f"样本 {card['sample_fmt']} 人次 · {card['total_label']} {card['total_fmt']} 次" for card in hunters["cards"]
        ],
        ".runnerup-rank": [f"{row['rank']:02d}" for card in hunters["cards"] for row in card["runners"]],
        ".runnerup-val": [row["average"] for card in hunters["cards"] for row in card["runners"]],
        ".threshold-banner strong": [str(min_picks)],
    })

    add_ranking("hunter", 8, board=True)
    add_ranking("survivor", 9, board=True)

    overall = map_overall_data(chapter)
    add(templates.render_map_overall_page, overall, {
        **win_rate_text(overall),
        ".overall-lead-main": [f"{overall['lead_prefix']} {overall['lead_games_fmt']} 场"],
        ".overall-lead-sub .num": [overall["lead_pp"]],
        ".map-top5-head .bias-meta": [f"平均 {overall['average_map_games_fmt']} 场 / 图"],
        ".map-mini-games": [f"{row['games_fmt']} 场" for row in overall["maps"]],
    })
    for index, row in enumerate(chapter["maps"], start=11):
        detail = map_detail_data(row, chapter["overall"], summary["top_each"], index, assets)
        add(templates.render_map_detail_page, detail, {
            **win_rate_text(detail), **ranking_text(detail),
            ".bias-pill": [detail["bias_badge"]],
            ".bias-row .bias-meta": [detail["sample_meta"]],
        })

    methodology = methodology_data(summary, min_picks)
    add(templates.render_methodology_page, methodology, {
        ".method-lines strong": [
            text for section in methodology["sections"] for line in section["lines_html"]
            for text in re.findall(r"<strong>(.*?)</strong>", line)
        ],
    })
    return pages


def comparison(expected, actual):
    return {"expected": expected, "actual": actual, "passed": expected == actual}


def reconcile_source(summary, pages):
    sides = summary["sides"]
    supplemental = summary["supplemental_statistics"]
    pairs = supplemental["hunter_pairs"]
    chapter = summary["map_chapter"]
    maps, overall = chapter["maps"], chapter["overall"]
    checks = {
        "participant_picks": comparison(summary["participant_picks"], sum(side["sample_picks"] for side in sides.values())),
        "pair_sample_matches": comparison(summary["match_count"], pairs["sample_matches"]),
        "pair_matches_sum": comparison(pairs["sample_matches"], sum(pair["matches"] for pair in pairs["pairs"])),
        "overall_map_games": comparison(summary["match_count"], overall["games"]),
        "map_games_sum": comparison(overall["games"], sum(row["games"] for row in maps)),
        "map_outcomes": comparison(
            {outcome: overall[outcome]["count"] for outcome in OUTCOMES},
            {outcome: sum(row[outcome]["count"] for row in maps) for outcome in OUTCOMES},
        ),
        "map_outcomes_sum": comparison(
            {row["name"]: row["games"] for row in maps},
            {row["name"]: sum(row[outcome]["count"] for outcome in OUTCOMES) for row in maps},
        ),
    }
    board_roles = {}
    for index, camp in enumerate(CAMPS, start=7):
        side, usage = sides[camp], summary["board_usage"][camp]
        board_page = pages[index]
        visible = [row["hero_id"] for row in board_page.data["roles"]]
        legacy_visible = summary["images"][index].get("usage_visible_roles")
        checks[f"{camp}_all_role_picks"] = comparison(side["sample_picks"], sum(row["picks"] for row in side["roles"]))
        checks[f"{camp}_board_role_picks"] = comparison(usage["sample_picks"], sum(row["picks"] for row in usage["roles"]))
        checks[f"{camp}_performance_sample_picks"] = comparison(usage["sample_picks"], supplemental[f"{camp}_metrics"]["sample_picks"])
        if legacy_visible is not None:
            checks[f"{camp}_legacy_visible_roles"] = comparison(legacy_visible, visible)
        board_roles[camp] = {
            "page": board_page.name,
            "positive_role_count": len(visible),
            "zero_sample_role_count": len(set(usage.get("zero_sample_role_ids", ())) |
                                          {row["hero_id"] for row in usage["roles"] if row["picks"] == 0}),
            "legacy_visible_role_count": len(legacy_visible) if legacy_visible is not None else None,
        }
    return {"passed": all(check["passed"] for check in checks.values()), "checks": checks, "board_roles": board_roles}


class RenderError(RuntimeError):
    """A rendering failure that should be reported by the CLI."""


class BrowserUnavailable(RenderError):
    """None of the installed Chromium browsers could be launched."""


def launch_browser(playwright):
    from playwright.sync_api import Error

    failures = []
    for name, path in BROWSER_PATHS:
        if not path.is_file():
            continue
        try:
            return playwright.chromium.launch(headless=True, executable_path=str(path), timeout=10_000), name
        except Error as exc:
            failures.append(f"{name} ({path}) {str(exc).splitlines()[0]}")
    try:
        return playwright.chromium.launch(headless=True, timeout=10_000), "Playwright Chromium"
    except Error as exc:
        failures.append(f"Playwright Chromium {str(exc).splitlines()[0]}")
        raise BrowserUnavailable("无法启动本机 Chrome、Edge 或 Playwright Chromium\n" + "\n".join(failures)) from exc


INSPECT_PAGE = r"""
async ({safeBox, tolerance, selectors}) => {
  await document.fonts.ready;
  const images = Array.from(document.images);
  await Promise.all(images.map(img => img.decode().catch(() => {})));
  const broken = images.filter(img => !img.complete || img.naturalWidth === 0)
    .map(img => ({src: img.currentSrc || img.getAttribute('src'), class_name: img.className}));

  function dimensions(element) {
    return {
      client_width: element.clientWidth, client_height: element.clientHeight,
      scroll_width: element.scrollWidth, scroll_height: element.scrollHeight,
      horizontal: element.scrollWidth > element.clientWidth + tolerance,
      vertical: element.scrollHeight > element.clientHeight + tolerance,
    };
  }

  const frame = document.querySelector('.safe-frame');
  const rect = frame?.getBoundingClientRect();
  const within = Boolean(rect && rect.width > 0 && rect.height > 0 &&
    rect.left >= safeBox[0] && rect.top >= safeBox[1] &&
    rect.right <= safeBox[2] && rect.bottom <= safeBox[3]);
  const sizes = frame ? dimensions(frame) : null;
  // Glass cards clip their children, so their overflow can be hidden from the frame's scroll sizes.
  const containers = frame?.querySelectorAll('.page-body, .glass-card, .rank-row, .compact-role-item') ?? [];
  const clipped = [];
  for (const element of containers) {
    const size = dimensions(element);
    if (size.horizontal || size.vertical) {
      const bounds = element.getBoundingClientRect();
      clipped.push({class_name: element.className, ...size,
        bounds: [bounds.left, bounds.top, bounds.right, bounds.bottom]});
    }
  }
  const text = Object.fromEntries(selectors.map(selector => [
    selector,
    Array.from(document.querySelectorAll(selector), node => node.textContent.replace(/\s+/g, ' ').trim()),
  ]));
  return {
    safe_frame: {bounds: rect ? [rect.left, rect.top, rect.right, rect.bottom] : null, passed: within},
    overflow: {...sizes, overflowing_elements: clipped,
      passed: Boolean(sizes && !sizes.horizontal && !sizes.vertical && clipped.length === 0)},
    image_loading: {count: images.length, broken, passed: broken.length === 0},
    text,
  };
}
"""


def inspect_page(page, expected_text=None):
    expected_text = expected_text or {}
    results = page.evaluate(INSPECT_PAGE, {
        "safeBox": list(SAFE_BOX), "tolerance": OVERFLOW_TOLERANCE, "selectors": list(expected_text),
    })
    found_text = results.pop("text")
    checks = {
        selector: comparison([" ".join(value.split()) for value in values], found_text[selector])
        for selector, values in expected_text.items()
    }
    results["data_checks"] = {"checks": checks, "passed": all(check["passed"] for check in checks.values())}
    results["passed"] = all(check["passed"] for check in results.values())
    return results


def image_info(path: Path) -> dict[str, Any]:
    from PIL import Image

    with Image.open(path) as image:
        size = list(image.size)
        image.verify()
    return {"name": path.name, "size": size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def render_pages(browser, pages, css_uri, target):
    debug = target / "html_debug"
    debug.mkdir()
    reports = []
    with browser.new_context(viewport={"width": SIZE[0], "height": SIZE[1]}, device_scale_factor=1) as context:
        page = context.new_page()
        for spec in pages:
            html_path = debug / Path(spec.name).with_suffix(".html")
            html_path.write_text(spec.html(css_uri), encoding="utf-8")
            page.goto(html_path.resolve().as_uri(), wait_until="load")
            audit = inspect_page(page, spec.expected_text)
            if not audit["image_loading"]["passed"]:
                urls = ", ".join(item["src"] or "(空路径)" for item in audit["image_loading"]["broken"])
                raise RenderError(f"{spec.name} 图片加载失败：{urls}")
            png = target / spec.name
            page.screenshot(path=str(png), animations="disabled", type="png")
            metadata = image_info(png)
            if metadata["size"] != list(SIZE):
                raise RenderError(f"{spec.name} 导出尺寸错误：{metadata['size']}")
            reports.append({**metadata, "html": html_path.relative_to(target).as_posix(), **audit})
    return reports


def build_previews(target, pages):
    from PIL import Image

    if __package__:
        from .poster_visuals import douyin_preview
    else:
        from poster_visuals import douyin_preview

    cols, rows = 3, 5
    tile = (SIZE[0] // 2, SIZE[1] // 2)
    overview = Image.new("RGB", (cols * tile[0], rows * tile[1]))
    for index, spec in enumerate(pages):
        with Image.open(target / spec.name) as image:
            overview.paste(image.resize(tile, Image.Resampling.LANCZOS),
                           (index % cols * tile[0], index // cols * tile[1]))
    overview.save(target / OVERVIEW_NAME, quality=94, subsampling=0)

    font = ROOT / "collector/data/poster_fonts/NotoSansSC-VF.ttf"
    with Image.open(target / pages[3].name) as image:
        douyin_preview(image, font, font, guide=True).save(target / SAFE_PREVIEW_NAME, quality=94)
    return [image_info(target / name) for name in (OVERVIEW_NAME, SAFE_PREVIEW_NAME)]


def validate_output(source: Path, output: Path) -> None:
    if source.is_relative_to(output) or DEFAULT_SOURCE.is_relative_to(output):
        raise ValueError(f"输出目录与原始周报重叠：{output}")
    for folder in (output, *output.parents):
        if any((folder / name).is_file() for name in (DEFAULT_SOURCE.name, "数据与口径.json")):
            raise ValueError(f"输出目录位于原有图片归档内：{folder}")


def publish(stage: Path, output: Path) -> None:
    """Publish a complete staged render. Keep unrelated files on reruns."""
    lock = output.with_name(f".{output.name}.publishing")
    lock.mkdir()
    try:
        if not output.exists():
            stage.rename(output)
            return

        files = sorted(path.relative_to(stage) for path in stage.rglob("*") if path.is_file())
        files.remove(Path(REPORT_NAME))
        files.append(Path(REPORT_NAME))
        backups = stage.parent / "previous"
        changes = []
        try:
            for relative in files:
                target = output / relative
                if target.resolve() != target or (target.exists() and not target.is_file()):
                    raise ValueError(f"无法替换生成文件：{target}")
                target.parent.mkdir(parents=True, exist_ok=True)
                backup = backups / relative
                if target.exists():
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    target.replace(backup)
                changes.append((target, backup))
                (stage / relative).replace(target)
        except (OSError, ValueError):
            for target, backup in reversed(changes):
                if backup.exists():
                    backup.replace(target)
                else:
                    target.unlink(missing_ok=True)
            raise
    finally:
        lock.rmdir()


def render_weekly_html(source: Path = DEFAULT_SOURCE, output: Path = DEFAULT_OUTPUT) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    source, output = source.resolve(), output.resolve()
    validate_output(source, output)
    source_bytes = source.read_bytes()
    summary = json.loads(source_bytes)
    assets = Assets()
    pages = build_pages(summary, assets)
    css_uri = assets.uri(templates.STYLES_PATH)
    data_audit = reconcile_source(summary, pages)

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".weekly-html-", dir=output.parent) as work:
        stage = Path(work) / "delivery"
        stage.mkdir()
        with sync_playwright() as playwright:
            browser, browser_name = launch_browser(playwright)
            with browser:
                browser_version = browser.version
                images = render_pages(browser, pages, css_uri, stage)
        previews = build_previews(stage, pages)
        report = {
            "schema_version": 1,
            "source": {"file": str(source), "sha256": hashlib.sha256(source_bytes).hexdigest()},
            "snapshot_date": summary["snapshot_date"],
            "browser": {"name": browser_name, "version": browser_version},
            "size": list(SIZE),
            "safe_box": list(SAFE_BOX),
            "overflow_tolerance_px": OVERFLOW_TOLERANCE,
            "passed": data_audit["passed"] and all(image["passed"] for image in images),
            "images": images,
            "previews": previews,
            "data_reconciliation": data_audit,
        }
        (stage / REPORT_NAME).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        publish(stage, output)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="用 Playwright 重绘周报十五图")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="周报的图片数据与口径 JSON")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="重绘输出目录")
    args = parser.parse_args(argv)
    try:
        report = render_weekly_html(args.source, args.output)
    except (RenderError, OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"{report['browser']['name']} 已生成 {len(report['images'])} 张周报图片，输出到 {args.output.resolve()}")
    if not report["passed"]:
        failed = [image["name"] for image in report["images"] if not image["passed"]]
        if failed:
            print(f"页面验收未通过：{', '.join(failed)}", file=sys.stderr)
        if not report["data_reconciliation"]["passed"]:
            print("源数据对账未通过", file=sys.stderr)
        print(f"详见 {REPORT_NAME}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
