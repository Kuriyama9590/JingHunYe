"""Published real snapshots are separate from the legacy/mock app.db."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(os.environ.get("JINGHUNYE_LIVE_DB", Path(__file__).resolve().parent.parent / "db" / "live.db"))
BOARD_POLICY_VERSION = "board-camp-no-ai-1347-v1"
POLICY_VERSION = "all-participants-no-ai-1347-v2"
SUPPORTED_POLICIES = {BOARD_POLICY_VERSION, POLICY_VERSION}
POLICY_DESCRIPTION = "榜前玩家公开战绩所涉及对局的全部参赛者；实际及原始模式均为1347，剔除AI、未知标记及不完整对局；每人计1人次，同局同角色分别累计；对局只纳入一次；胜平率＝（胜＋平）÷出场人次。"
SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE roles (
    side TEXT NOT NULL CHECK(side IN ('hunter','survivor')),
    role_id INTEGER NOT NULL CHECK(role_id > 0), name TEXT NOT NULL,
    PRIMARY KEY(side, role_id)
);
CREATE TABLE battles (battle_id TEXT PRIMARY KEY, battle_time TEXT NOT NULL);
CREATE TABLE battle_players (
    battle_id TEXT NOT NULL REFERENCES battles(battle_id),
    player_id TEXT NOT NULL, side TEXT NOT NULL, role_id INTEGER NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('win','tie','loss')),
    PRIMARY KEY(battle_id, player_id),
    FOREIGN KEY(side, role_id) REFERENCES roles(side, role_id)
);
CREATE INDEX idx_live_role ON battle_players(side, role_id);
"""


@contextmanager
def get_conn(db_path=None):
    path = Path(db_path or DB_PATH).resolve()
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def get_meta(conn):
    import json
    return {r["key"]: json.loads(r["value"]) for r in conn.execute("SELECT * FROM meta")}
