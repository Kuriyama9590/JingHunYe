# -*- coding: utf-8 -*-
"""对局解析管线：大神接口原始响应 -> 标准结构 -> SQLite。

用法：
    python parse_battle.py --sample              # 用内置样例跑通管线（写入 db/sample.db）
    python parse_battle.py --raw-file resp.json  # 解析一个从 Charles 保存的响应 JSON

核心设计：字段映射全部集中在 3 个函数里（is_horror_night / parse_battle_detail /
map_role），抓包后只需要改这里，入库与统计逻辑完全不用动。
"""
import argparse
import json
import sys
from pathlib import Path

# 让 collector 能复用 server/db.py 的建表逻辑
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from db import get_conn  # noqa: E402

# ================= [TODO-抓包] 模式与角色映射，抓包后按真实值替换 =================

# 逃出惊魂夜的判定：模式ID（优先）或模式名关键词，抓到什么填什么
HORROR_NIGHT_MODE_IDS = {9001}          # 占位：见 server/seed_mock.py 同名常量
HORROR_NIGHT_NAME_KEYS = ("惊魂夜", "逃出惊魂夜")

# 角色ID -> (名称, 阵营) 映射，抓包后逐步补全（配合 docs/03 的映射表）
ROLE_MAP = {
    1: ("追捕·Alpha", "hunter"), 2: ("追捕·Beta", "hunter"),
    3: ("追捕·Gamma", "hunter"), 4: ("追捕·Delta", "hunter"),
    5: ("逃生·01", "survivor"), 6: ("逃生·02", "survivor"),
    7: ("逃生·03", "survivor"), 8: ("逃生·04", "survivor"),
    9: ("逃生·05", "survivor"), 10: ("逃生·06", "survivor"),
    11: ("逃生·07", "survivor"), 12: ("逃生·08", "survivor"),
}

# ==============================================================================


def is_horror_night(raw: dict) -> bool:
    """判断一条对局记录是否为逃出惊魂夜模式。字段名抓包后按真实响应调整。"""
    mode_id = raw.get("modeId") or raw.get("mode_id")
    if mode_id is not None and int(mode_id) in HORROR_NIGHT_MODE_IDS:
        return True
    name = raw.get("modeName") or raw.get("mode_name") or ""
    return any(k in str(name) for k in HORROR_NIGHT_NAME_KEYS)


def map_role(role_raw) -> tuple[int, str, str] | None:
    """原始角色字段 -> (role_id, name, side)。抓包后按真实结构调整。"""
    role_id = role_raw.get("roleId") or role_raw.get("role_id") if isinstance(role_raw, dict) else role_raw
    if role_id is None:
        return None
    role_id = int(role_id)
    if role_id not in ROLE_MAP:  # 未知角色：先记下来，映射表补全后重跑
        print(f"[warn] 未知角色ID {role_id}，请补充 ROLE_MAP")
        return None
    return role_id, *ROLE_MAP[role_id]


def parse_battle_detail(raw: dict) -> dict | None:
    """原始对局详情 -> 标准结构。返回 None 表示不是惊魂夜/解析失败。

    标准结构：
    {
      "battle_id": str, "battle_time": "YYYY-MM-DD HH:MM", "hunter_win": 0/1,
      "players": [{"player_id","nickname","role_id","side","is_win","rank"}]
    }
    """
    if not is_horror_night(raw):
        return None
    try:
        # ---- 字段名假设区：抓包后按真实响应逐一对齐 ----
        battle_id = str(raw.get("battleId") or raw.get("battle_id"))
        battle_time = (raw.get("battleTime") or raw.get("create_time") or "")[:16]
        players_raw = raw.get("players") or raw.get("playerList") or []
        hunter_win = raw.get("hunterWin")
        if hunter_win is None:  # 没有整体胜负字段时，从任一玩家的 result 推断
            for p in players_raw:
                side = (p.get("camp") or p.get("side") or "").lower()
                if side.startswith("hunt"):
                    hunter_win = 1 if p.get("win") or p.get("result") == "win" else 0
                    break
        parsed_players = []
        for p in players_raw:
            mapped = map_role(p.get("role") or p.get("roleId"))
            if not mapped:
                continue
            role_id, _name, side = mapped
            is_win = p.get("win")
            if is_win is None:
                is_win = (1 if p.get("result") in ("win", 1, "1") else 0) if p.get("result") is not None else None
            parsed_players.append({
                "player_id": str(p.get("playerId") or p.get("roleId") or p.get("uid")),
                "nickname": p.get("nickname") or p.get("name"),
                "role_id": role_id,
                "side": side,
                "is_win": is_win,
                "rank": p.get("rank") or p.get("tier"),
            })
        if not parsed_players:
            return None
        return {"battle_id": battle_id, "battle_time": battle_time,
                "hunter_win": hunter_win, "players": parsed_players}
    except Exception as e:
        print(f"[warn] 对局解析失败 {raw.get('battleId')}: {e}")
        return None


def save_to_db(conn, parsed: dict) -> int:
    """标准结构入库（幂等：battle_id 已存在则跳过）。返回写入的明细行数。"""
    # 同步角色映射表（新库/映射表更新后重跑采集时自动补齐）
    conn.executemany(
        "INSERT OR REPLACE INTO roles(role_id, name, side) VALUES(?,?,?)",
        [(rid, name, side) for rid, (name, side) in ROLE_MAP.items()],
    )
    cur = conn.execute("SELECT 1 FROM battles WHERE battle_id=?", (parsed["battle_id"],))
    if cur.fetchone():
        return 0
    conn.execute(
        "INSERT OR IGNORE INTO battles(battle_id, mode_id, battle_time, hunter_win) VALUES(?,?,?,?)",
        (parsed["battle_id"], 9001, parsed["battle_time"], parsed["hunter_win"]),
    )
    for p in parsed["players"]:
        conn.execute(
            "INSERT OR IGNORE INTO players(player_id, nickname) VALUES(?,?)",
            (p["player_id"], p["nickname"]),
        )
        conn.execute(
            "INSERT OR REPLACE INTO battle_players"
            "(battle_id, player_id, role_id, side, is_win, rank) VALUES(?,?,?,?,?,?)",
            (parsed["battle_id"], p["player_id"], p["role_id"], p["side"], p["is_win"], p["rank"]),
        )
    conn.commit()
    return len(parsed["players"])


# ---------------------------------------------------------------- 内置样例

# [TODO-抓包] 下面是"假设"的响应结构，用于跑通管线。
# 抓包后把真实响应贴进来对齐字段，或直接用 --raw-file 喂真实文件。
SAMPLE_DETAIL = {
    "battleId": "sample_0001",
    "modeId": 9001,
    "modeName": "逃出惊魂夜",
    "battleTime": "2026-10-30 21:35:02",
    "hunterWin": 1,
    "players": [
        {"playerId": "p001", "nickname": "夜行者", "roleId": 1, "camp": "hunter", "win": 1, "rank": "钻石"},
        {"playerId": "p002", "nickname": "小猎手", "roleId": 2, "camp": "hunter", "win": 1, "rank": "铂金"},
        {"playerId": "p003", "nickname": "阿毛", "roleId": 5, "camp": "survivor", "win": 0, "rank": "黄金"},
        {"playerId": "p004", "nickname": "波波", "roleId": 6, "camp": "survivor", "win": 0, "rank": "白银"},
        {"playerId": "p005", "nickname": "查理", "roleId": 7, "camp": "survivor", "win": 0, "rank": None},
        {"playerId": "p006", "nickname": "蛋蛋", "roleId": 5, "camp": "survivor", "win": 0, "rank": "青铜II"},
        {"playerId": "p007", "nickname": "飞飞", "roleId": 8, "camp": "survivor", "win": 0, "rank": "青铜I"},
        {"playerId": "p008", "nickname": "咕咕", "roleId": 9, "camp": "survivor", "win": 0, "rank": "白银"},
        {"playerId": "p009", "nickname": "琳琳", "roleId": 6, "camp": "survivor", "win": 0, "rank": "黄金"},
        {"playerId": "p010", "nickname": "默默", "roleId": 7, "camp": "survivor", "win": 0, "rank": "未知段位"},
    ],
}


def run_sample():
    """内置样例跑通整个解析->入库管线（写独立的 db/sample.db，不碰主库）。"""
    db_file = Path(__file__).resolve().parent.parent / "db" / "sample.db"
    conn = get_conn(db_file)
    try:
        parsed = parse_battle_detail(SAMPLE_DETAIL)
        assert parsed, "样例应被识别为惊魂夜对局"
        n = save_to_db(conn, parsed)
        print(f"[ok] 样例解析入库成功：{n} 条明细 -> {db_file}")
        row = conn.execute(
            "SELECT bp.player_id, r.name, bp.side, bp.is_win "
            "FROM battle_players bp JOIN roles r ON r.role_id = bp.role_id LIMIT 5"
        ).fetchall()
        for r in row:
            print(f"     {r['player_id']:<5} {r['name']:<10} {r['side']:<9} win={r['is_win']}")
    finally:
        conn.close()


def run_raw_file(path: str):
    """解析一个 Charles 导出的响应 JSON 文件（调试真实数据用）。"""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    parsed = parse_battle_detail(raw)
    if parsed is None:
        print("[skip] 不是惊魂夜对局或解析失败")
        return
    print(json.dumps(parsed, ensure_ascii=False, indent=2))
    if input("写入主库 app.db? (y/N): ").strip().lower() == "y":
        conn = get_conn()
        try:
            print("[ok] 写入", save_to_db(conn, parsed), "条")
        finally:
            conn.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="对局解析管线")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--sample", action="store_true", help="用内置样例跑通管线")
    g.add_argument("--raw-file", help="解析指定的响应JSON文件")
    args = ap.parse_args()
    if args.sample:
        run_sample()
    else:
        run_raw_file(args.raw_file)
