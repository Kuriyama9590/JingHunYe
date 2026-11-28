"""Read-only API for validated real leaderboard snapshots."""
import sqlite3
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from live_db import get_conn, get_meta, SUPPORTED_POLICIES

app = FastAPI(title="惊魂夜数据站", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])

ROLE_RANK_SQL = """
SELECT r.role_id, r.side, r.name, COUNT(bp.player_id) AS picks,
       SUM(CASE WHEN bp.outcome='win' THEN 1 ELSE 0 END) AS wins,
       SUM(CASE WHEN bp.outcome='tie' THEN 1 ELSE 0 END) AS ties,
       SUM(CASE WHEN bp.outcome='loss' THEN 1 ELSE 0 END) AS losses,
       ROUND(100.0*COUNT(bp.player_id)/NULLIF(
           (SELECT COUNT(*) FROM battle_players WHERE side=r.side),0),2) AS pick_rate,
       ROUND(100.0*SUM(CASE WHEN bp.outcome IN ('win','tie') THEN 1 ELSE 0 END)
           /NULLIF(COUNT(bp.player_id),0),2) AS win_rate
FROM roles r LEFT JOIN battle_players bp ON bp.role_id=r.role_id AND bp.side=r.side
WHERE r.side=:side GROUP BY r.side,r.role_id ORDER BY {order} DESC, r.role_id ASC
"""


def metadata(conn):
    meta = get_meta(conn)
    if meta.get("is_mock") is not False or meta.get("policy_version") not in SUPPORTED_POLICIES:
        raise ValueError("Unverified data source")
    return meta


@app.middleware("http")
async def unavailable_snapshot(request, call_next):
    from fastapi.responses import JSONResponse
    try:
        return await call_next(request)
    except (sqlite3.Error, ValueError, KeyError):
        return JSONResponse(status_code=503, content={"detail": "真实数据暂不可用，请稍后重试"})


def context(meta):
    return {**{k: meta[k] for k in ("batch_id", "policy_version", "policy_description", "collected_at", "scope_label", "rate_label")},
            "updated_at": meta["collected_at"][:19].replace("T", " ") + "（北京时间）"}


@app.get("/api/summary")
def summary():
    with get_conn() as conn:
        meta = metadata(conn)
        counts = conn.execute("""SELECT COUNT(*) total_picks, COUNT(DISTINCT player_id) total_players,
            COUNT(DISTINCT battle_id) total_battles FROM battle_players""").fetchone()
        span = conn.execute("SELECT MIN(battle_time),MAX(battle_time) FROM battles").fetchone()
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(meta["collected_at"])).total_seconds()
        return {
            **meta, **dict(counts), "time_from": span[0], "time_to": span[1],
            "updated_at": meta["collected_at"][:19].replace("T", " ") + "（北京时间）",
            "is_stale": age > 3 * 86400,
            "side_samples": {r["side"]: r["n"] for r in conn.execute("SELECT side,COUNT(*) n FROM battle_players GROUP BY side")},
        }


@app.get("/api/roles")
def roles(side: Literal["hunter", "survivor"], sort: Literal["win_rate", "pick_rate", "picks"] = "pick_rate"):
    with get_conn() as conn:
        meta = metadata(conn)
        rows = [dict(r) for r in conn.execute(ROLE_RANK_SQL.format(order=sort), {"side": side})]
        return {**context(meta), "side": side, "sort": sort, "count": len(rows), "roles": rows}


@app.get("/api/role/{role_id}")
def role_detail(role_id: int, side: Optional[Literal["hunter", "survivor"]] = None):
    with get_conn() as conn:
        meta = metadata(conn)
        candidates = conn.execute("SELECT * FROM roles WHERE role_id=? AND (? IS NULL OR side=?)", (role_id, side, side)).fetchall()
        if not candidates:
            raise HTTPException(404, "role not found")
        if len(candidates) > 1:
            raise HTTPException(400, "side is required for this role ID")
        base = dict(candidates[0])
        stat = next(dict(r) for r in conn.execute(ROLE_RANK_SQL.format(order="picks"), {"side": base["side"]}) if r["role_id"] == role_id)
        trend = [dict(r) for r in conn.execute("""
            SELECT substr(b.battle_time,1,10) day, COUNT(*) picks,
                SUM(bp.outcome='win') wins,SUM(bp.outcome='tie') ties,SUM(bp.outcome='loss') losses,
                ROUND(100.0*SUM(bp.outcome IN ('win','tie'))/COUNT(*),2) win_rate
            FROM battle_players bp JOIN battles b USING(battle_id)
            WHERE bp.role_id=? AND bp.side=? GROUP BY day ORDER BY day
        """, (role_id, base["side"]))]
        return {**context(meta), **base, "stats": stat, "trend": trend, "tiers": [],
                "tier_note": "当前样本未提供可靠的逐局段位，暂无段位分布"}


@app.get("/api/meta/roles")
def role_map():
    with get_conn() as conn:
        meta = metadata(conn)
        return {**context(meta), "roles": [dict(r) for r in conn.execute("SELECT * FROM roles ORDER BY side,role_id")]}


@app.get("/api/health")
def health():
    with get_conn() as conn:
        meta = metadata(conn)
        count = conn.execute("SELECT COUNT(*) FROM battle_players").fetchone()[0]
        if not count:
            raise ValueError("Empty snapshot")
        return {"ok": True, "is_mock": False, "batch_id": meta["batch_id"], "collected_at": meta["collected_at"]}
