"""Data, browser diagnostics, and delivery checks for the HTML weekly report."""

import hashlib
import json
from copy import deepcopy

import pytest

import render_weekly_html as weekly


@pytest.fixture(scope="module")
def summary():
    return json.loads(weekly.DEFAULT_SOURCE.read_bytes())


@pytest.fixture(scope="module")
def pages(summary):
    return weekly.build_pages(summary)


def test_filenames_and_cover_use_archived_data(summary, pages):
    assert [page.name for page in pages] == [entry["name"] for entry in summary["images"]]
    assert len(pages) == 15
    cover = pages[0].data
    assert cover["date_text"] == summary["snapshot_date"].replace("-", ".")
    assert cover["issue_label"] == summary["issue_label"]
    assert cover["pills"] == [
        {"label": "有效样本", "value": "8,817 场"},
        {"label": "新增专题", "value": "4 图胜率"},
        {"label": "礼温登顶", "value": "31.34%"},
    ]
    assert cover["bg_uri"] == (weekly.ROOT / summary["cover_art"]["artwork_file"]).as_uri()
    assert "%E7" in cover["bg_uri"]
    assert pages[1].data["bg_uri"] == (weekly.ROOT / "collector/data/poster_decor/night_border_v1.png").as_uri()


@pytest.mark.parametrize(("delta", "direction", "magnitude"), [
    ("1.006", "↑", "1.01"), ("-0.36", "↓", "0.36"), ("-0.00", "→", "0.00"),
])
def test_briefing_uses_snapshot_runs_and_signed_changes(summary, delta, direction, magnitude):
    briefing = deepcopy(summary["briefing"])
    source = briefing["data_comparison"]
    source["baseline_run_id"] = "20261001_110000"
    source["baseline_matches"] = 1234
    source["selected_changes"][0]["change_pp"] = delta
    assets = weekly.Assets()
    data = weekly.briefing_data(briefing, assets)
    first = data["changes"][0]
    assert data["comparison_subtitle"] == "10.01 → 11.20 采集快照对比"
    assert data["sample_text"] == "有效对局 1,234 → 3,066 场"
    assert "10.01" in data["footer_note"]
    assert (first["direction"], first["change_pp"], first["previous_rate"], first["current_rate"]) == (
        direction, magnitude, "30.95", "31.95",
    )
    assert first["avatar_uri"] == (assets.avatar_dir / assets.roles["hunter:8"]["icon"]).as_uri()
    assert data["game_update"]["release_date_label"] == briefing["game_updates"]["release_date_label"]
    assert data["game_update"]["visual_uri"] == (weekly.ROOT / briefing["game_updates"]["visual"]["file"]).as_uri()
    assert data["editorial_notes"]["visual_uri"] == (weekly.ROOT / briefing["personal"]["visual"]["file"]).as_uri()


def test_rankings_preserve_each_scope_and_all_positive_board_roles(summary, pages):
    for index, camp in ((2, "hunter"), (3, "survivor")):
        side = summary["sides"][camp]
        data = pages[index].data
        assert [stat["value"] for stat in data["stats"]] == [
            f"{summary['match_count']:,}", f"{side['sample_picks']:,}", str(len(side["roles"])),
        ]
        assert [row["hero_id"] for row in data["roles"]] == [row["hero_id"] for row in side["roles"]]
        assert data["roles"][0]["rate_str"] == side["roles"][0]["pick_rate_percent"]
        assert data["roles"][0]["prop_uri"].startswith("file:///")

    for index, camp in ((7, "hunter"), (8, "survivor")):
        side = summary["board_usage"][camp]
        data = pages[index].data
        assert [stat["value"] for stat in data["stats"]] == [
            f"{side['board_players']:,}", f"{side['players_with_samples']:,}", f"{side['sample_picks']:,}",
        ]
        assert [row["hero_id"] for row in data["roles"]] == summary["images"][index]["usage_visible_roles"]
        assert data["roles"][0]["rate_str"] == side["roles"][0]["usage_rate_percent"]
        assert data["col_count"] == "使用次数"
        assert data["col_rate"] == "使用占比"
    assert len(pages[8].data["roles"]) == 20
    assert "5 个角色为 0 样本" in pages[8].data["footer_note"]
    assert "第 09 – 18 名" in pages[8].html(weekly.templates.STYLES_PATH.as_uri())


def test_board_drops_explicit_zero_rows_before_resolving_avatars(summary):
    edited = deepcopy(summary)
    side = edited["board_usage"]["survivor"]
    side["roles"].append({**side["roles"][-1], "picks": 0, "hero_id": side["zero_sample_role_ids"][-1]})
    data = weekly.ranking_data(edited, "survivor", 9, weekly.Assets(), board=True)
    assert len(data["roles"]) == 20
    assert "5 个角色为 0 样本" in data["footer_note"]


def test_pairs_and_performance_use_the_correct_denominators(summary, pages):
    data = summary["supplemental_statistics"]
    pairs = data["hunter_pairs"]
    assert pages[4].data["sample_matches_fmt"] == f"{pairs['sample_matches']:,}"
    assert [row["matches_fmt"] for row in pages[4].data["pairs"]] == [f"{row['matches']:,}" for row in pairs["pairs"][:3]]
    for index, camp in ((5, "survivor"), (6, "hunter")):
        source = data[f"{camp}_metrics"]
        page = pages[index].data
        assert page["min_picks"] == data["minimum_observed_picks"]
        assert page["sample_picks_fmt"] == f"{source['full_field_picks']:,}"
        for card, metric in zip(page["cards"], source["metrics"].values(), strict=True):
            leader = metric["leader"]
            assert (card["hero_id"], card["average"], card["unit"], card["sample_fmt"]) == (
                leader["hero_id"], leader["average"], metric["unit"], f"{leader['observed_picks']:,}",
            )
            assert leader["observed_picks"] >= page["min_picks"]

    hunters = deepcopy(data["hunter_metrics"])
    hunters["metrics"]["hit"]["roles"].reverse()
    cards = weekly.performance_data(hunters, "hunter", data["minimum_observed_picks"], weekly.Assets())["cards"]
    assert [card["total_label"] for card in cards] == ["累计命中", "累计击倒"]
    assert [card["total_fmt"] for card in cards] == ["27,519", "2,648"]
    assert [row["rank"] for row in cards[0]["runners"]] == [2, 3]
    assert [row["average"] for row in cards[0]["runners"]] == ["28.40", "26.29"]


def test_map_differences_top_fives_and_methodology(summary, pages):
    overall = pages[9].data
    assert (overall["lead_prefix"], overall["lead_games_fmt"], overall["lead_pp"]) == ("逃生多赢", "565", "6.41")
    assert overall["average_map_games_fmt"] == "2,204"
    maps = summary["map_chapter"]["maps"]
    for page, source, (side, delta) in zip(
        pages[10:14], maps, (("hunter", "+4.57"), ("survivor", "6.76"), ("survivor", "0.92"), ("hunter", "+3.17")),
        strict=True,
    ):
        data = page.data
        assert data["name"] == source["name"]
        assert data["bg_uri"] == (weekly.ROOT / "素材/周报地图背景" / f"{source['name']}.png").as_uri()
        assert data["bias_side"] == side
        assert data["bias_badge"].endswith(f"{delta} pp")
        assert [row["hero_id"] for row in data["roles"]] == [row["hero_id"] for row in source["hunter_roles"][:5]]
    methods = pages[14].data["sections"]
    assert len(methods) == 4
    assert "<strong>4</strong> 批" in methods[0]["lines_html"][0]
    assert "<strong>2026.11.02—2026.11.19</strong>" in methods[0]["lines_html"][1]
    assert "<strong>8,817</strong> 场、<strong>88,170</strong> 人次" in methods[0]["lines_html"][2]
    assert "<strong>100</strong> 人次" in methods[2]["lines_html"][0]
    assert "<strong>300</strong>" in methods[3]["lines_html"][0]


def test_reconciliation_catches_a_source_count_mismatch(summary, pages):
    assert weekly.reconcile_source(summary, pages)["passed"]
    corrupt = {**summary, "match_count": summary["match_count"] + 1}
    audit = weekly.reconcile_source(corrupt, pages)
    assert not audit["passed"]
    assert not audit["checks"]["pair_sample_matches"]["passed"]
    assert not audit["checks"]["overall_map_games"]["passed"]


def test_asset_uris_and_output_protection(summary, tmp_path):
    assets = weekly.Assets()
    file = tmp_path / "中文 #.png"
    file.touch()
    uri = assets.uri(file)
    assert uri == file.resolve().as_uri()
    assert "%20%23.png" in uri
    assert assets.prop("hunter", 9999) == ""
    with pytest.raises(FileNotFoundError):
        assets.uri(file.with_name("missing.png"))
    with pytest.raises(ValueError, match="原始周报"):
        weekly.validate_output(weekly.DEFAULT_SOURCE, weekly.DEFAULT_SOURCE.parent)
    with pytest.raises(ValueError, match="图片归档"):
        weekly.validate_output(weekly.DEFAULT_SOURCE, weekly.DEFAULT_SOURCE.parent / "html")
    unsafe = {**summary, "images": [{"name": "01_../invalid.png"}, *summary["images"][1:]]}
    with pytest.raises(ValueError, match="PNG 文件名"):
        weekly.build_pages(unsafe, assets)


@pytest.fixture
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser, _ = weekly.launch_browser(playwright)
        except weekly.BrowserUnavailable as error:
            pytest.skip(str(error))
        with browser:
            yield browser


def test_browser_detects_broken_images_and_clipped_content(browser, tmp_path):
    good = weekly.Assets().avatar("hunter", 2)
    missing = (tmp_path / "损坏.png").as_uri()
    html = tmp_path / "验证.html"
    html.write_text(f"""
    <meta charset="utf-8">
    <style>
    .safe-frame {{ position: absolute; left: 64px; top: 140px; width: 836px; height: 1076px; }}
    .glass-card {{ overflow: hidden; height: 30px; }}
    img {{ width: 20px; height: 20px; }}
    </style>
    <main class="safe-frame">
      <img src="{good}">
      <div class="glass-card"><div class="value">8,817 场</div></div>
    </main>
    """, encoding="utf-8")
    with browser.new_context(viewport={"width": 1080, "height": 1440}, device_scale_factor=1) as context:
        page = context.new_page()
        page.goto(html.as_uri())
        valid = weekly.inspect_page(page, {".value": ["8,817 场"]})
        assert valid["passed"]
        assert valid["safe_frame"]["bounds"] == [64, 140, 900, 1216]
        assert valid["image_loading"]["count"] == 1
        assert not weekly.inspect_page(page, {".value": ["6,000 场"]})["data_checks"]["passed"]

        page.locator(".value").evaluate("(el) => el.style.height = '100px'")
        nested = weekly.inspect_page(page)
        assert nested["overflow"]["overflowing_elements"][0]["class_name"] == "glass-card"
        assert not nested["overflow"]["passed"]
        assert not nested["overflow"]["vertical"]

        page.locator(".safe-frame").evaluate("(el) => el.style.left = '63px'")
        page.locator(".glass-card").evaluate("(el) => el.style.width = '840px'")
        page.locator(".safe-frame").evaluate("(el, src) => el.append(Object.assign(new Image(), {src}))", missing)
        broken = weekly.inspect_page(page)
        assert not broken["safe_frame"]["passed"]
        assert broken["overflow"]["horizontal"]
        assert broken["image_loading"]["broken"][0]["src"] == missing
        assert not broken["image_loading"]["passed"]

        broken_html = page.content()
    stage = tmp_path / "stage"
    stage.mkdir()
    spec = weekly.WeeklyPage("缺图.png", lambda *_: broken_html, {}, {})
    with pytest.raises(weekly.RenderError, match="图片加载失败"):
        weekly.render_pages(browser, [spec], "", stage)
    assert not (stage / spec.name).exists()


def test_renders_and_audits_all_15_pages(summary, tmp_path):
    pytest.importorskip("playwright.sync_api")
    from PIL import Image

    output = tmp_path / "十五图 HTML"
    try:
        weekly.render_weekly_html(weekly.DEFAULT_SOURCE, output)
    except weekly.BrowserUnavailable as error:
        pytest.skip(str(error))
    report = json.loads((output / weekly.REPORT_NAME).read_bytes())
    expected_names = [entry["name"] for entry in summary["images"]]
    assert sorted(path.name for path in output.glob("*.png")) == expected_names
    assert [entry["name"] for entry in report["images"]] == expected_names
    assert report["source"]["sha256"] == hashlib.sha256(weekly.DEFAULT_SOURCE.read_bytes()).hexdigest()
    assert report["data_reconciliation"]["passed"]
    assert report["data_reconciliation"]["board_roles"]["survivor"]["positive_role_count"] == 20
    for entry in report["images"]:
        png = output / entry["name"]
        with Image.open(png) as image:
            assert (image.format, image.size) == ("PNG", (1080, 1440))
            image.verify()
        assert entry["size"] == [1080, 1440]
        assert entry["sha256"] == hashlib.sha256(png.read_bytes()).hexdigest()
        assert entry["safe_frame"]["bounds"] == [64, 140, 900, 1216]
        assert entry["image_loading"]["count"] > 0
        assert entry["image_loading"]["passed"], entry
        assert entry["data_checks"]["passed"], entry
        assert entry["overflow"]["passed"], entry
        assert (output / entry["html"]).is_file()
    assert report["passed"]
    for name, size in ((weekly.OVERVIEW_NAME, (1620, 3600)), (weekly.SAFE_PREVIEW_NAME, (1080, 1920))):
        with Image.open(output / name) as image:
            assert (image.format, image.size) == ("JPEG", size)
            image.verify()
