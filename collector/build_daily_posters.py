"""Build one daily publication with verified rankings and optional full-field cards."""
import argparse
import collections
import hashlib
import json
import math
import os
import sys
import tempfile
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "server"))
from import_snapshot import CST, default_source, prepare

SIZE = (1080, 1440)
# Conservative photo-card inset. The 180 px right gutter and 224 px bottom
# gutter contain decoration only, for Douyin's interaction rail and caption.
SAFE_BOX = (64, 140, 900, 1216)
DECOR_DIR = ROOT / "collector/data/poster_decor"
CAMPS = {"hunter": "追捕", "survivor": "逃生"}
FONT_DIR = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
ART_DIR = ROOT / "collector/data/poster_assets"


def poster_default_source(requested_date):
    manifest = ROOT / "outputs/daily_images/latest_publication.json"
    if manifest.exists():
        entry = json.loads(manifest.read_text(encoding="utf-8"))
        if entry.get("snapshot_date") == requested_date.isoformat() and entry.get("source"):
            if entry.get("independently_verified") is not True:
                raise ValueError("出图来源尚未通过独立数据复核")
            source = (ROOT / entry["source"]).resolve()
            if not source.is_relative_to(ROOT / "capture/analysis"):
                raise ValueError("出图来源必须位于本项目的采集目录内")
            if hashlib.sha256(source.read_bytes()).hexdigest() != entry["source_sha256"]:
                raise ValueError("已复核的出图来源发生变化，请重新完成数据复核")
            return source
    return default_source()


def percentage(numerator, denominator):
    return str((Decimal(numerator) * 100 / Decimal(denominator)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP))


def summarize(data, requested_date):
    """Use only this run, keeping historical battles returned by today's profiles."""
    if data.get("stat_scope") != "all_participants":
        raise ValueError("图片必须使用全员口径来源，不能使用旧的仅榜内统计")
    run_id = data.get("run_id", "")
    if not run_id or Path(run_id).name != run_id or any(c not in "0123456789_" for c in run_id):
        raise ValueError("缺少合法的独立采集批次编号")
    started, finished = data.get("started_at"), data.get("finished_at")
    if any(not isinstance(t, (int, float)) or not math.isfinite(t) or t <= 0
           for t in (started, finished)) or started > finished:
        raise ValueError("采集起止时间无效")
    stamps = [datetime.fromtimestamp(t, CST) for t in (started, finished)]
    if any(t.date() != requested_date for t in stamps):
        raise ValueError(f"只允许使用{requested_date}当天开始并完成的一批数据；"
                         f"本批采集于{stamps[0]:%Y-%m-%d %H:%M}至{stamps[1]:%Y-%m-%d %H:%M}")
    if not run_id.startswith(requested_date.strftime("%Y%m%d") + "_"):
        raise ValueError("批次编号与采集日期不一致")
    top = data.get("top_each")
    if not isinstance(top, int) or top < 1:
        raise ValueError("榜单范围无效")
    for camp in CAMPS:
        ranks = sorted(r.get("rank", 0) for r in data["rows"] if r["camp"] == camp)
        if ranks != list(range(1, top + 1)):
            raise ValueError("两榜必须完整且属于同一采集批次")
    names, battles, records, meta = prepare(data)
    if any(datetime.fromisoformat(t) > stamps[1] for t in battles.values()):
        raise ValueError("对局时间晚于采集完成时间")
    counts = collections.Counter((r[2], r[3]) for r in records)
    sides = {}
    for camp in CAMPS:
        total = sum(n for (c, _), n in counts.items() if c == camp)
        roles = sorted((dict(hero_id=hero, name=names[(c, hero)], picks=n,
                             pick_rate_percent=percentage(n, total))
                        for (c, hero), n in counts.items() if c == camp),
                       key=lambda r: (-r["picks"], r["hero_id"]))
        previous, rank = None, 0
        for index, role in enumerate(roles, 1):
            if role["picks"] != previous:
                rank = index
            role["rank"] = rank
            previous = role["picks"]
        sides[camp] = {"sample_picks": total, "roles": roles}
    return {
        "schema_version": 1, "run_id": run_id,
        "snapshot_date": requested_date.isoformat(),
        "collection_started_at": stamps[0].isoformat(),
        "collected_at": meta["collected_at"], "policy_version": meta["policy_version"],
        "scope": "当天单批采集的最近可查公开战绩涉及对局，去重后统计全部参赛者",
        "date_definition": "北京时间采集日期，不是对局发生日期；不合并往日快照",
        "pick_rate_definition": "角色出场人次 / 本阵营总人次；同局重复角色逐人累计",
        "match_count": len(battles), "participant_picks": len(records),
        "daily_roster_audit": data.get('daily_roster_audit'),
        "full_response_archive": data.get('full_response_archive'),
        "top_each": top, "leaderboard_players": meta["leaderboard_players"],
        "public_players": meta["public_players"],
        "unavailable_players": meta["unavailable_players"],
        "battle_time_min": min(battles.values()), "battle_time_max": max(battles.values()),
        "sides": sides,
    }


from poster_visuals import Canvas, render, render_cover, render_methodology, douyin_preview
from poster_comparison import attach_comparison, attach_preference_comparison


def load_art(summary):
    payload = (ART_DIR / "avatars.json").read_bytes()
    catalog = json.loads(payload)
    names = json.loads((ROOT / "collector/data/role_names.json").read_text(encoding="utf-8"))
    art = {}
    checked = set()
    for camp, side in summary["sides"].items():
        for role in side["roles"]:
            key = camp + ":" + str(role["hero_id"])
            if key not in catalog["roles"]:
                raise ValueError("缺少对应的游戏原始头像：" + key)
            entry = catalog["roles"][key]
            expected = names[entry["name_key"]]
            if role["name"] != expected and not role["name"].endswith("（" + expected + "）"):
                raise ValueError("角色名称与头像对应表不符：" + key)
            for field in ("icon", "card"):
                filename = entry[field]
                if Path(filename).name != filename:
                    raise ValueError("Invalid avatar filename")
                if filename not in checked:
                    info = next(f for f in catalog["files"].values() if f["file"] == filename)
                    if hashlib.sha256((ART_DIR / filename).read_bytes()).hexdigest() != info["png_sha256"]:
                        raise ValueError("Game portrait checksum failed")
                    checked.add(filename)
            art[key] = {field: Image.open(ART_DIR / entry[field]).convert("RGBA") for field in ("icon", "card")}
    summary["art"] = {"source": catalog["source"], "avatar_roles": len(art),
                      "manifest_sha256": hashlib.sha256(payload).hexdigest()}
    return art


def build(source, requested_date, output=None, font_path=None, bold_path=None, compare_to=None,
          page_count=None, layout_version=None, issue_number=None, cover_layout=None, issue_label=None):
    source = Path(source).resolve()
    payload = source.read_bytes()
    source_data = json.loads(payload)
    summary = summarize(source_data, requested_date)
    if page_count is None:
        page_count = 9 if source_data.get('full_response_archive') else 4
    if page_count not in (4,6,8,9) or (page_count>4 and not source_data.get('full_response_archive')):
        raise ValueError('图片页数与完整字段来源不一致')
    selected_layout = layout_version if layout_version is not None else 8 if page_count==9 else 7 if page_count>4 else 5
    if (page_count==9) != (selected_layout>=8):
        raise ValueError('追捕表现九图需要对应的新版统计与排版')
    supplemental = page_count>4
    if supplemental:
        from supplemental_statistics import summarize_supplemental
        summary['supplemental_statistics'] = summarize_supplemental(source, source_data,
            metric_semantics_version='full-response-per-pick-v1' if selected_layout<=6 else
                                     'full-response-per-pick-v3' if selected_layout>=8 else 'full-response-per-pick-v2')
    if page_count>=8:
        from player_preferences import summarize_preferences
        summary['player_preferences'] = summarize_preferences(source,source_data)
    summary['page_count'] = page_count
    settings_path = source.parent / '图片生成设置.json'
    settings = json.loads(settings_path.read_text(encoding='utf-8')) if settings_path.exists() else {}
    if selected_layout>=8:
        legacy_comments = {
            'hunter': '你礼爷爷依旧五级大轰炸',
            'survivor': '聆听，囚徒惨叫的哀嚎！',
        }
        comments = settings.get('performance_comments',
            legacy_comments if summary['run_id']=='20261110_093227' else {'hunter':'','survivor':''})
        if (not isinstance(comments, dict) or set(comments)!=set(CAMPS) or
                any(not isinstance(value, str) for value in comments.values())):
            raise ValueError('表现页文案必须包含hunter和survivor两个字符串，可留空待补写')
        summary['performance_comments'] = comments
    attach_comparison(summary, compare_to, ROOT)
    if page_count>=8:
        summary['preference_layout_version'] = 2
        attach_preference_comparison(summary, compare_to, ROOT)
    summary["source_sha256"] = hashlib.sha256(payload).hexdigest()
    summary["source_file"] = source.relative_to(ROOT).as_posix() if source.is_relative_to(ROOT) else source.name
    summary["template_version"] = selected_layout
    if selected_layout>=7:
        summary['cover_layout'] = cover_layout or settings.get('cover_layout', 'classic_framed_top_three')
        summary['issue_number'] = issue_number if issue_number is not None else settings.get('issue_number')
        if summary['cover_layout'] in ('unframed_character_collage_v1','douyin_hero_v1'):
            if type(summary['issue_number']) is not int or summary['issue_number']<1:
                raise ValueError('本期封面缺少有效期号')
            summary['issue_label'] = issue_label or (settings.get('issue_label') if settings.get('issue_number')==summary['issue_number'] else None)
            summary['issue_label'] = summary['issue_label'] or f"第{summary['issue_number']}期"
        if summary['cover_layout']=='douyin_hero_v1':
            cover_manifest = ROOT/'collector/data/cover_assets/manifest.json'
            summary['cover_art'] = {'manifest':'collector/data/cover_assets/manifest.json',
                                    'manifest_sha256':hashlib.sha256(cover_manifest.read_bytes()).hexdigest()}
    if summary['template_version']>=7:
        from role_frame_decor import ROLE_THEMES, role_frame_manifest
        role_manifest, role_manifest_sha = role_frame_manifest()
        summary['role_frame_decoration'] = {
            'source': 'image_gen',
            'file': 'collector/role_frame_decor.py',
            'sha256': hashlib.sha256((ROOT / 'collector/role_frame_decor.py').read_bytes()).hexdigest(),
            'themes': {key: value for key, value in ROLE_THEMES.items()},
            'asset_manifest': 'collector/data/role_frame_assets/manifest.json',
            'asset_manifest_sha256': role_manifest_sha,
        }
    summary["layout"] = {"platform": "douyin_photo", "aspect_ratio": "3:4", "size": list(SIZE),
                         "safe_box": list(SAFE_BOX), "right_gutter_px": SIZE[0] - SAFE_BOX[2],
                         "bottom_gutter_px": SIZE[1] - SAFE_BOX[3],
                         "overlay_preview": "示意遮挡，不是抖音实机截图；具体位置随设备、版本和文案长度变化"}
    summary["decoration"] = {"source": "AI-created themed border; game portraits use verified original PNGs",
                              "file": "collector/data/poster_decor/night_border_v1.png",
                              "sha256": hashlib.sha256((DECOR_DIR / "night_border_v1.png").read_bytes()).hexdigest()}
    summary["decoration"]["brass_corner_sha256"] = hashlib.sha256((DECOR_DIR / "brass_corner_v1.png").read_bytes()).hexdigest()
    summary["decoration"]["panel_styles"] = ["雕花铜饰", "蒸汽管道", "档案纸签", "旧木板", "警戒封条", "幽光裂纹"]
    return render_summary(summary, output, font_path, bold_path)


def render_summary(summary, output=None, font_path=None, bold_path=None):
    """Draw a publication from its reviewed role-level statistics."""
    requested_date = date.fromisoformat(summary["snapshot_date"])
    page_count = summary.get("page_count", 4)
    if page_count not in (4, 6, 8, 9):
        raise ValueError("未识别的日榜图片页数")
    publication_label = {4: '四图', 6: '六图', 8: '八图', 9: '九图'}[page_count]
    supplemental = page_count > 4
    output = Path(output or ROOT / "outputs/daily_images" / requested_date.isoformat() / (summary["run_id"] + '_' + publication_label))
    bundled_font = ROOT / "collector/data/poster_fonts/NotoSansSC-VF.ttf"
    font_path = Path(font_path or (bundled_font if bundled_font.exists() else
                                  FONT_DIR / "NotoSansSC-VF.ttf" if (FONT_DIR / "NotoSansSC-VF.ttf").exists()
                                  else FONT_DIR / "msyh.ttc"))
    bold_path = Path(bold_path or (font_path if "Noto" in font_path.name else FONT_DIR / "msyhbd.ttc"))
    summary["typography"] = {"title": "ZCOOL KuaiLe", "body": font_path.stem,
                              "numbers_and_dates": font_path.stem, "all_text_artistic": False,
                              "font_file": font_path.name, "title_font_license": "OFL-1.1"}
    art = load_art(summary)
    # Render the whole publication in memory before touching previous output.
    images = {
        "封面": render_cover(summary, font_path, bold_path, art),
        "追捕出场率": render(summary, "hunter", font_path, bold_path, art),
        "逃生出场率": render(summary, "survivor", font_path, bold_path, art),
    }
    if supplemental:
        from supplemental_visuals import render_hunter_pairs, render_survivor_metrics
        images['追捕组合'] = render_hunter_pairs(summary, font_path, bold_path, art)
        images['逃生表现'] = render_survivor_metrics(summary, font_path, bold_path, art)
    if page_count==9:
        from supplemental_visuals import render_hunter_metrics
        images['追捕表现'] = render_hunter_metrics(summary, font_path, bold_path, art)
    if page_count>=8:
        from preference_visuals import render_preferences
        images['榜前追捕常用角色'] = render_preferences(summary,'hunter',font_path,bold_path,art)
        images['榜前逃生常用角色'] = render_preferences(summary,'survivor',font_path,bold_path,art)
    images['统计口径说明'] = render_methodology(summary, font_path, bold_path)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".posters-", dir=output) as stage:
        stage = Path(stage)
        files = []
        for index, (label, image) in enumerate(images.items(), 1):
            name = f"{index:02}_{label}_{requested_date.isoformat()}.png"
            image.save(stage / name, format="PNG", optimize=True, dpi=(144, 144))
            with Image.open(stage / name) as check:
                check.verify()
            files.append({"name": name, "size": list(SIZE),
                          "critical_elements_checked": len(image.info["critical_bounds"]),
                          "avatar_scale_checks": image.info.get("avatar_scale_checks", []),
                          "metric_layout_checks": image.info.get("metric_layout_checks", []),
                          "header_layout_checks": image.info.get("header_layout_checks", []),
                          "role_frame_checks": image.info.get("role_frame_checks", []),
                          "role_frame_decor_checks": image.info.get("role_frame_decor_checks", []),
                          "preferences_visible_roles": image.info.get("preferences_visible_roles", []),
                          "preferences_zero_vote_roles": image.info.get("preferences_zero_vote_roles", []),
                          "preference_title": image.info.get("preference_title"),
                          "preference_comparison_label": image.info.get("preference_comparison_label"),
                          "preference_header_checks": image.info.get("preference_header_checks"),
                          "cover_character_checks": image.info.get("cover_character_checks", []),
                          "performance_comment": image.info.get("performance_comment"),
                          "sha256": hashlib.sha256((stage / name).read_bytes()).hexdigest()})
        summary["images"] = files
        preview = Image.new("RGB", (1080, 720 * math.ceil(page_count / 2)))
        for index, img in enumerate(images.values()):
            preview.paste(img.resize((540, 720), Image.Resampling.LANCZOS), ((index % 2) * 540, (index // 2) * 720))
        overview_name = publication_label + '总览.jpg'
        preview.save(stage / overview_name, quality=94)
        douyin_preview(images["逃生出场率"], font_path, bold_path).save(stage / "抖音遮挡模拟.jpg", quality=94)
        douyin_preview(images["逃生出场率"], font_path, bold_path, guide=True).save(stage / "安全区域校对.jpg", quality=94)
        (stage / "图片数据与口径.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        caption = (
            f"{requested_date:%m月%d日}惊魂夜角色出场率｜追捕+逃生\n\n"
            f"本次采集：{summary['collected_at']}（北京时间）\n"
            f"两榜各前{summary['top_each']}名公开战绩涉及的{summary['match_count']:,}场有效去重对局，统计全部参赛者。\n"
            f"追捕{summary['sides']['hunter']['sample_picks']:,}人次，逃生{summary['sides']['survivor']['sample_picks']:,}人次。\n"
            "同局两名矿工计两次，其他角色相同；剔除AI、未知标记及不完整对局。\n"
            f"样本对局时间：{summary['battle_time_min']}至{summary['battle_time_max']}。\n"
            "只使用当天单批抓取的最近可查样本，不合并历史快照；不是当天完整战绩或全服统计。\n"
        )
        if summary.get("comparison", {}).get("available"):
            caption += f"对比上期：{summary['comparison']['snapshot_date']}；率差按两期图示出场率相减，以百分点计。\n"
        if supplemental:
            control_description = ('控制为事件条数，不是控制时长。' if summary['supplemental_statistics']['metric_semantics_version']=='full-response-per-pick-v1'
                                   else '控制按游戏眩晕计数字段统计，不是事件表条数或控制时长。')
            caption += ('新增追捕同场组合前三；组合不分前后，每场计一组。\n'
                        '逃生四项按角色有返回值的出场人次取平均，含零值；缺失和null不补零。\n'
                        '充能为原始进度点，牵制为原始时长值（未确认单位）；救援为次数，' + control_description + '\n'
                        '角色样本量不同；此图描述样本表现，不作为角色强度结论。\n')
        if page_count==9:
            caption += ('新增追捕表现之最：平均命中、平均击倒，均以对应角色有返回值的出场人次为分母。\n'
                        '命中、击倒使用游戏返回的总计数，不将技能事件条数或特定条件下的击倒次数当作总数。\n'
                        '击倒是次数，不是去重人数；同一逃生者被反复击倒会多次累计，场均可以超过8。\n'
                        '两项均包含零值，缺失与null不补零；展示样本数，不设最低角色样本门槛。\n')
        if page_count>=8:
            prefs=summary['player_preferences']
            caption += (f"榜前300常用角色：追捕{prefs['hunter']['eligible_players']}人、逃生{prefs['survivor']['eligible_players']}人满足至少5场本人本阵营有效样本。\n"
                        '每人1票，投给本人使用最多的角色，并列时平分；票占比不是逐局出场率。\n'
                        '角色出场率统计有效去重对局中的全部参赛者（含路人），以该阵营总出场人次为分母；同一玩家多次出场会累计。\n'
                        '常用角色票占比以达标榜内玩家数为分母，每位玩家合计1票；票数含并列分票，票数不等于支持人数。\n'
                        '两种百分比的范围、分母和权重不同，不能直接相减或视为同一出场率。\n'
                        '未公开与样本不足者不参与，不代表两榜300人全员偏好。图中展示获票角色，0票不等于无人使用；全部角色精确分票见数据记录。\n')
            if prefs['comparison'].get('available'):
                caption += (f"常用角色与{prefs['comparison']['snapshot_date']}对比，"
                            '升降按常用角色名次计算，票差为两期图示票占比之差，单位为百分点。\n')
        (stage / "发布配文.txt").write_text(caption, encoding="utf-8")
        # The manifest is replaced last, so its hashes verify a complete set.
        for name in [f["name"] for f in files] + [overview_name, "抖音遮挡模拟.jpg", "安全区域校对.jpg",
                                                 "发布配文.txt", "图片数据与口径.json"]:
            os.replace(stage / name, output / name)
    return output, summary


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--source", type=Path, help="单批全员发布原始汇总，默认读取最新成功来源")
    inputs.add_argument("--summary", type=Path, help="已审定的角色级日榜汇总 JSON")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(CST).date(),
                        help="采集日期YYYY-MM-DD，默认北京时间今天；旧批次必须明确指定旧日期")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--font", type=Path)
    parser.add_argument("--bold-font", type=Path)
    parser.add_argument("--compare-to", type=Path, help="上期完整角色榜单记录；默认查找最近一期已存档榜单")
    args = parser.parse_args()
    try:
        if args.summary:
            if args.output is None:
                parser.error("--summary 需配合 --output 指定复现目录")
            archived = json.loads(args.summary.read_text(encoding="utf-8"))
            output, summary = render_summary(archived, args.output, args.font, args.bold_font)
        else:
            output, summary = build(args.source or poster_default_source(args.date), args.date,
                                    args.output, args.font, args.bold_font, args.compare_to)
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f"未生成图片：{error}\n")
    print(json.dumps({"output": str(output), "date": summary["snapshot_date"],
                      "matches": summary["match_count"], "images": [f["name"] for f in summary["images"]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
