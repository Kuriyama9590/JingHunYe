# -*- coding: utf-8 -*-
"""数据库层：SQLite 连接与建表。

表结构（对应"逃出惊魂夜"2v8 对局：每局 2 追捕 + 8 逃生）：
  players         玩家表（滚雪球采样遇到的玩家）
  battles         对局表（一场惊魂夜对局一行）
  battle_players  对局-玩家-角色 行（每局 10 行，统计的最小粒度）
  roles           角色 ID -> 名称 映射（抓包后逐步补全）
  meta            元信息（数据是否 mock、更新时间等）
"""
import sqlite3
from pathlib import Path

# 数据库文件位置：项目根目录/db/app.db
DB_PATH = Path(__file__).resolve().parent.parent / "db" / "app.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS roles (
    role_id   INTEGER PRIMARY KEY,
    name      TEXT NOT NULL,
    side      TEXT NOT NULL CHECK (side IN ('hunter', 'survivor'))
);

CREATE TABLE IF NOT EXISTS players (
    player_id  TEXT PRIMARY KEY,
    nickname   TEXT,
    first_seen TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS battles (
    battle_id   TEXT PRIMARY KEY,          -- 接口返回的对局唯一ID，用于去重
    mode_id     INTEGER,                    -- 逃出惊魂夜模式的标识（抓包后确认取值）
    season      TEXT,                       -- 赛季标识（如有）
    battle_time TEXT,                       -- 对局时间 ISO8601
    hunter_win  INTEGER,                    -- 1=追捕方胜, 0=逃生方胜, NULL=未知
    raw_json    TEXT                        -- 原始响应留档（可选，排查用）
);

CREATE TABLE IF NOT EXISTS battle_players (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    battle_id  TEXT NOT NULL REFERENCES battles(battle_id),
    player_id  TEXT NOT NULL,
    role_id    INTEGER NOT NULL,
    side       TEXT NOT NULL CHECK (side IN ('hunter', 'survivor')),
    is_win     INTEGER,                     -- 1=胜 0=负 NULL=未知
    rank       TEXT,                        -- 该玩家当时的段位（如有）
    UNIQUE (battle_id, player_id)
);

CREATE INDEX IF NOT EXISTS idx_bp_role   ON battle_players(role_id);
CREATE INDEX IF NOT EXISTS idx_bp_battle ON battle_players(battle_id);
CREATE INDEX IF NOT EXISTS idx_b_time    ON battles(battle_time);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


def get_conn(db_path: Path = None) -> sqlite3.Connection:
    """打开数据库连接（自动建库建表）。row_factory 让查询结果可以按列名取值。"""
    path = Path(db_path) if db_path else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # 采集写入和API读取并发更稳
    conn.executescript(SCHEMA)
    return conn


def set_meta(conn: sqlite3.Connection, key: str, value: str):
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    conn.commit()


def get_meta(conn: sqlite3.Connection, key: str, default: str = None) -> str:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default
