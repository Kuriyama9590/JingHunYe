# -*- coding: utf-8 -*-
"""灌入模拟数据（mock），让小程序/后端在没有真实抓包数据时就能完整跑通。

用法：
    cd server
    python seed_mock.py            # 生成 400 场对局到 db/app.db
    python seed_mock.py --wipe     # 清空所有表重新生成

⚠️ 所有角色名均为占位名！抓包完成后：
   1. 用《03-接口分析记录》里的角色ID映射表替换 ROLES
   2. 确认 MODE_ID_HORROR_NIGHT 的真实取值（parse_battle.py 里）
   3. 重新灌真实数据前先 --wipe 清掉 mock
"""
import argparse
import random
import sqlite3
from datetime import datetime, timedelta

from db import get_conn, set_meta

# ---------------------------------------------------------------- 配置区

random.seed(42)  # 固定随机种子，保证每次生成的 mock 数据一致（便于核对）

MODE_ID_HORROR_NIGHT = 9001  # 占位：逃出惊魂夜模式ID，抓包后替换为真实值

# 角色表：role_id 从 1 起。占位名 -> 抓包后替换为真实角色ID与名称
ROLES = [
    # (role_id, name, side, 出场权重)   权重模拟真实环境的出场梯度
    (1, "追捕·Alpha",   "hunter",   40),
    (2, "追捕·Beta",    "hunter",   30),
    (3, "追捕·Gamma",   "hunter",   20),
    (4, "追捕·Delta",   "hunter",   10),
    (5, "逃生·01",      "survivor", 22),
    (6, "逃生·02",      "survivor", 18),
    (7, "逃生·03",      "survivor", 16),
    (8, "逃生·04",      "survivor", 13),
    (9, "逃生·05",      "survivor", 11),
    (10, "逃生·06",     "survivor", 9),
    (11, "逃生·07",     "survivor", 7),
    (12, "逃生·08",     "survivor", 4),
]

TIERS = ["青铜III", "青铜II", "青铜I", "白银", "黄金", "铂金", "钻石", "巅峰"]

N_BATTLES = 400          # 生成对局数
HUNTER_WIN_BASE = 0.42   # 追捕方整体胜率基准（mock 假设）
ROLE_WIN_DELTA = {       # 各角色相对基准的胜率浮动（模拟强度差异）
    1: +0.06, 2: +0.02, 3: -0.03, 4: -0.08,
    5: +0.05, 6: +0.02, 7: 0.00, 8: -0.02, 9: -0.04, 10: -0.06, 11: +0.01, 12: -0.05,
}


def weighted_choice(items):
    """按权重随机选一个 (role_id, name, side, w) 元组。"""
    total = sum(it[3] for it in items)
    x = random.uniform(0, total)
    acc = 0
    for it in items:
        acc += it[3]
        if x <= acc:
            return it
    return items[-1]


def seed(wipe: bool = False):
    conn = get_conn()
    try:
        if wipe:
            for t in ("battle_players", "battles", "players", "roles", "meta"):
                conn.execute(f"DELETE FROM {t}")
            print("[wipe] 已清空所有表")

        # 1) 角色映射
        conn.executemany(
            "INSERT OR REPLACE INTO roles(role_id, name, side) VALUES(?,?,?)",
            [(r[0], r[1], r[2]) for r in ROLES],
        )

        # 2) 玩家池：mock 用编号玩家
        n_players = 120
        conn.executemany(
            "INSERT OR REPLACE INTO players(player_id, nickname) VALUES(?,?)",
            [(f"mock_p{p:04d}", f"玩家{p:04d}") for p in range(n_players)],
        )

        # 3) 对局
        hunters = [r for r in ROLES if r[2] == "hunter"]
        survivors = [r for r in ROLES if r[2] == "survivor"]
        now = datetime.now()
        for i in range(N_BATTLES):
            battle_time = (now - timedelta(
                days=random.uniform(0, 30),
                hours=random.uniform(0, 24),
            )).replace(microsecond=0).isoformat(" ", "minutes")
            battle_id = f"mock_b{i:05d}"

            # 每局 2 追捕（可同角色）+ 8 逃生（同角色数量不限，简化）
            h_picks = [weighted_choice(hunters) for _ in range(2)]
            s_picks = [weighted_choice(survivors) for _ in range(8)]

            # 追捕方胜率：基准 + 双追捕角色的浮动均值 + 抖动
            delta = (ROLE_WIN_DELTA[h_picks[0][0]] + ROLE_WIN_DELTA[h_picks[1][0]]) / 2
            hunter_win = 1 if random.random() < HUNTER_WIN_BASE + delta else 0

            conn.execute(
                "INSERT OR REPLACE INTO battles"
                "(battle_id, mode_id, battle_time, hunter_win) VALUES(?,?,?,?)",
                (battle_id, MODE_ID_HORROR_NIGHT, battle_time, hunter_win),
            )

            rows = []
            for pick, side, win in (
                *[(p, "hunter", hunter_win) for p in h_picks],
                *[(p, "survivor", 1 - hunter_win) for p in s_picks],
            ):
                pid = f"mock_p{random.randrange(n_players):04d}"
                # 个别对局"胜负未知/段位缺失"的情况也模拟一点，检验 NULL 健壮性
                is_win = None if random.random() < 0.01 else win
                rank = random.choice(TIERS) if random.random() < 0.9 else None
                rows.append((battle_id, pid, pick[0], side, is_win, rank))
            conn.executemany(
                "INSERT OR REPLACE INTO battle_players"
                "(battle_id, player_id, role_id, side, is_win, rank) VALUES(?,?,?,?,?,?)",
                rows,
            )

        set_meta(conn, "is_mock", "1")
        set_meta(conn, "updated_at", datetime.now().isoformat(" ", "minutes"))
        conn.commit()

        # 4) 自检输出
        c = conn.execute("SELECT COUNT(*) c FROM battles").fetchone()["c"]
        p = conn.execute("SELECT COUNT(*) c FROM battle_players").fetchone()["c"]
        print(f"[ok] 生成对局 {c} 场，明细 {p} 条 -> db/app.db")
        sample = conn.execute(
            "SELECT name, COUNT(*) n FROM battle_players bp "
            "JOIN roles r ON r.role_id=bp.role_id GROUP BY name ORDER BY n DESC LIMIT 5"
        ).fetchall()
        print("[ok] 出场数 TOP5:", {r["name"]: r["n"] for r in sample})
    finally:
        conn.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--wipe", action="store_true", help="清空后重新生成")
    args = ap.parse_args()
    seed(wipe=args.wipe)
