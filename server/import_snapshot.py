"""Validate and publish an offline leaderboard snapshot without touching app.db."""
import argparse
import collections
import hashlib
import json
import math
import os
import sqlite3
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

from live_db import DB_PATH, SCHEMA, BOARD_POLICY_VERSION, POLICY_DESCRIPTION, POLICY_VERSION, get_conn, get_meta

ROOT = Path(__file__).resolve().parent.parent
SOURCE_MANIFEST = ROOT / "capture/analysis/latest_snapshot.json"


def default_source():
    if not SOURCE_MANIFEST.exists():
        return ROOT / "capture/analysis/追逃榜前300_原始汇总.json"
    manifest = json.loads(SOURCE_MANIFEST.read_text(encoding="utf-8"))
    path = (ROOT / manifest["source"]).resolve()
    if not path.is_relative_to(ROOT / "capture/analysis"):
        raise ValueError("Latest source must remain inside capture/analysis")
    return path


DEFAULT_SOURCE = default_source()
CST = timezone(timedelta(hours=8))


def prepare(data):
    all_participants = data.get('stat_scope') == 'all_participants'
    if data.get("normalization_checks") != []:
        raise ValueError("Source normalization checks are missing or not clean")
    finished = data.get("finished_at")
    if not isinstance(finished, (int, float)) or not math.isfinite(finished) or finished <= 0:
        raise ValueError("Missing collection finish time")
    memberships = {}
    for row in data["rows"]:
        key = (row["avatar_id"], row["camp"])
        if not key[0] or key[1] not in ("hunter", "survivor") or key in memberships:
            raise ValueError("Invalid or duplicate leaderboard membership")
        memberships[key] = row.get("sample") is not None
    if not memberships:
        raise ValueError("Empty leaderboard")
    roles, battles, records, seen = {}, {}, [], {}
    audit = collections.Counter()
    source_records = data['participant_battles'] if all_participants else data['player_battles']
    for record in source_records:
        camp, avatar = record["camp"], record["avatar_id"]
        bid, hero = record["battle_id"], record["hero_id"]
        if camp not in ('hunter', 'survivor'):
            raise ValueError('Unknown participant camp')
        if not all_participants and (avatar, camp) not in memberships:
            audit["other_camp_or_outside_board"] += 1
            continue
        if not all_participants and not memberships[(avatar, camp)]:
            raise ValueError("Record attributed to a player with unavailable history")
        if not isinstance(hero, int) or hero <= 0 or not bid or bid.startswith("mock_"):
            raise ValueError("Invalid real battle or role ID")
        if record.get("source") != "official_battle_history_response":
            raise ValueError("Unverified record source")
        name = record.get("hero_display_name") or record.get("hero_name")
        if not name:
            raise ValueError("Real role name is required")
        if (camp, hero) in roles and roles[(camp, hero)] != name:
            raise ValueError("Conflicting role names")
        roles[(camp, hero)] = name
        if record.get("match_type") != 1347 or record.get("original_match_type") != 1347:
            audit["unconfirmed_mode"] += 1
            continue
        if (record.get("battle_has_ai") is not False or record.get("is_ai") != 0 or
                record.get("ai_player_count") != 0 or record.get("unknown_ai_player_count") != 0):
            audit["ai_or_unknown"] += 1
            continue
        if record.get("players_returned") != 10:
            audit["incomplete_match"] += 1
            continue
        if record.get("role_audit_status") != "fields_agree":
            raise ValueError("Player/role cross-check is not verified")
        outcome = record["outcome"]
        if outcome not in ("win", "tie", "loss"):
            raise ValueError("Unknown outcome must not become a loss")
        stamp = datetime.fromisoformat(record["battle_time_cst"])
        if stamp.tzinfo is None:
            raise ValueError("Battle time must include its timezone")
        battle_time = stamp.astimezone(CST).isoformat()
        if bid in battles and battles[bid] != battle_time:
            raise ValueError("Conflicting battle times")
        battles[bid] = battle_time
        item = (bid, avatar, camp, hero, outcome)
        key = (bid, avatar)
        if key in seen:
            if seen[key] != item:
                raise ValueError("Conflicting duplicate player battle")
            audit["duplicates"] += 1
            continue
        seen[key] = item
        records.append(item)
        audit["included_" + camp] += 1
    if not records:
        raise ValueError("No publishable samples; keep the previous snapshot")
    if all_participants:
        groups = collections.defaultdict(list)
        for item in records:
            groups[item[0]].append(item)
        allowed = [({'win'}, {'loss'}), ({'loss'}, {'win'}), ({'tie'}, {'tie'})]
        for bid, people in groups.items():
            if collections.Counter(p[2] for p in people) != {'hunter': 2, 'survivor': 8}:
                raise ValueError('Full-match statistics require exactly 2 hunters and 8 survivors')
            outcomes = ({p[4] for p in people if p[2] == 'survivor'}, {p[4] for p in people if p[2] == 'hunter'})
            if outcomes not in allowed:
                raise ValueError('Participant outcomes do not reconcile')
    public_ids = {avatar for (avatar, camp), public in memberships.items() if public}
    board_ids = {avatar for avatar, camp in memberships}
    meta = {
        "schema_version": 1, "policy_version": POLICY_VERSION if all_participants else BOARD_POLICY_VERSION,
        "policy_description": POLICY_DESCRIPTION if all_participants else "仅榜内玩家、本榜阵营；实际及原始模式均为1347；剔除AI和未知标记；胜平率＝（胜＋平）÷出场人次。", "is_mock": False,
        "stat_scope": 'all_participants' if all_participants else 'board_players',
        "rate_label": "胜平率", "rate_definition": "(wins + ties) / picks",
        "scope_label": ("两榜前%s名公开战绩涉及的去重对局 · 全部参赛者" if all_participants else "两榜前%s名公开战绩 · 仅榜内玩家、本榜阵营") % data["top_each"],
        "top_each": data["top_each"], "leaderboard_players": len(board_ids),
        "public_players": len(public_ids), "unavailable_players": len(board_ids - public_ids),
        "source_player_records": len(source_records),
        "source_profile_records": len(data['player_battles']),
        "collected_at": datetime.fromtimestamp(finished, CST).isoformat(), "audit": dict(audit),
        "snapshot_date": datetime.fromtimestamp(finished, CST).strftime("%Y-%m-%d"),
    }
    return roles, battles, records, meta


def backup_database(path, backup_dir):
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / (path.stem + "-" + datetime.now(CST).strftime("%Y%m%d-%H%M%S-%f") + ".db")
    with get_conn(path) as source:
        dest = sqlite3.connect(target)
        try:
            source.backup(dest)
        finally:
            dest.close()
    return target


def publish(source=DEFAULT_SOURCE, db_path=DB_PATH):
    source, db_path = Path(source).resolve(), Path(db_path).resolve()
    payload = source.read_bytes()
    roles, battles, records, meta = prepare(json.loads(payload))
    meta["source_sha256"] = hashlib.sha256(payload).hexdigest()
    meta["source_file"] = source.name
    meta["batch_id"] = meta['policy_version'] + ":" + meta["source_sha256"][:16]
    if db_path.exists():
        with get_conn(db_path) as conn:
            old = get_meta(conn)
            if old.get("batch_id") == meta["batch_id"] and conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok":
                return {"changed": False, **old}
    db_path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix="live-staging-", suffix=".db", dir=db_path.parent)
    os.close(handle)
    staging = Path(name)
    try:
        conn = sqlite3.connect(staging)
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.executescript(SCHEMA)
            conn.executemany("INSERT INTO roles VALUES(?,?,?)", [(c, h, n) for (c, h), n in roles.items()])
            conn.executemany("INSERT INTO battles VALUES(?,?)", battles.items())
            conn.executemany("INSERT INTO battle_players VALUES(?,?,?,?,?)", records)
            conn.executemany("INSERT INTO meta VALUES(?,?)", [(k, json.dumps(v, ensure_ascii=False)) for k, v in meta.items()])
            conn.commit()
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or conn.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("Staging database validation failed")
        finally:
            conn.close()
        backups = db_path.parent / "backups"
        if db_path.exists():
            backup_database(db_path, backups)
        legacy = db_path.parent / "app.db"
        if legacy.exists() and not list(backups.glob("app-*.db")):
            backup_database(legacy, backups)
        os.replace(staging, db_path)
    finally:
        if staging.exists():
            staging.unlink()
    return {"changed": True, **meta}


def activate_source(source, result):
    source = Path(source).resolve()
    if not source.is_relative_to(ROOT / "capture/analysis"):
        raise ValueError("Active source must remain inside capture/analysis")
    pointer = {"source": source.relative_to(ROOT).as_posix(), "batch_id": result["batch_id"],
               "collected_at": result["collected_at"], "policy_version": result["policy_version"]}
    temporary = SOURCE_MANIFEST.with_suffix(".tmp")
    temporary.write_text(json.dumps(pointer, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, SOURCE_MANIFEST)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--activate-source", action="store_true", help="Use this source for future default imports after successful publication")
    args = parser.parse_args()
    result = publish(args.source, args.db)
    if args.activate_source:
        activate_source(args.source, result)
    print(json.dumps({k: result[k] for k in ("changed", "batch_id", "collected_at", "audit")}, ensure_ascii=False))
