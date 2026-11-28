"""Compare every HTTP role/detail against an independent offline aggregation."""
import argparse
import collections
import json
import urllib.error
import urllib.request
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from import_snapshot import DEFAULT_SOURCE, ROOT


def percent(numerator, denominator):
    # SQLite ROUND and Excel number formats round half up for these nonnegative rates.
    return float((Decimal(100) * numerator / denominator).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)) if denominator else None


def verify(base, source, report_path):
    data = json.loads(source.read_text(encoding="utf-8"))
    board = {(r["avatar_id"], r["camp"]) for r in data["rows"] if r["sample"] is not None}
    expected = collections.defaultdict(collections.Counter)
    all_participants = data.get('stat_scope') == 'all_participants'
    source_records = data['participant_battles'] if all_participants else data['player_battles']
    seen = set()
    for row in source_records:
        if ((all_participants or (row["avatar_id"], row["camp"]) in board) and
                row["match_type"] == row["original_match_type"] == 1347 and
                row["battle_has_ai"] is False and row["players_returned"] == 10):
            key = (row['battle_id'], row['avatar_id'])
            if key in seen:
                continue
            seen.add(key)
            expected[row["camp"], row["hero_id"]]["picks"] += 1
            expected[row["camp"], row["hero_id"]][row["outcome"]] += 1

    def get(path):
        with urllib.request.urlopen(base + path, timeout=10) as response:
            return json.load(response)

    summary, checked = get("/api/summary"), []
    assert summary['total_picks'] == len(seen)
    if all_participants:
        assert summary['total_picks'] == summary['total_battles'] * 10
        assert summary['side_samples']['hunter'] == summary['total_battles'] * 2
        assert summary['side_samples']['survivor'] == summary['total_battles'] * 8
    id_sets = {}
    for side in ("hunter", "survivor"):
        rows = get("/api/roles?side=" + side)["roles"]
        id_sets[side] = {row["role_id"] for row in rows}
        for row in rows:
            expected_row = expected[side, row["role_id"]]
            assert row["picks"] == expected_row["picks"]
            for field, result in (("wins", "win"), ("ties", "tie"), ("losses", "loss")):
                assert row[field] == expected_row[result]
            n = expected_row["picks"]
            assert row["win_rate"] == percent(expected_row["win"] + expected_row["tie"], n)
            denominator = sum(value["picks"] for (camp, hero), value in expected.items() if camp == side)
            assert row["pick_rate"] == percent(n, denominator)
            detail = get("/api/role/%s?side=%s" % (row["role_id"], side))
            assert detail["stats"] == row
            for field in ("picks", "wins", "ties", "losses"):
                assert sum(day[field] for day in detail["trend"]) == row[field]
            for day in detail["trend"]:
                assert day["win_rate"] == percent(day["wins"] + day["ties"], day["picks"])
            assert detail["tiers"] == []
        assert sum(row["picks"] for row in rows) == summary["side_samples"][side]
        checked.extend(rows)
        for sort in ("win_rate", "pick_rate", "picks"):
            values = [r[sort] for r in get("/api/roles?side=%s&sort=%s" % (side, sort))["roles"]]
            assert values == sorted(values, key=lambda x: (x is not None, x or 0), reverse=True)
    active_keys = {(row["side"], row["role_id"]) for row in checked if row["picks"]}
    assert active_keys == {key for key, value in expected.items() if value["picks"]}
    errors = [("/api/roles?side=invalid", 422), ("/api/roles?side=hunter&sort=x", 422),
              ("/api/role/999999?side=hunter", 404)]
    overlap = id_sets["hunter"] & id_sets["survivor"]
    if overlap:
        errors.append(("/api/role/%s" % min(overlap), 400))
    for path, code in errors:
        try:
            get(path)
        except urllib.error.HTTPError as error:
            assert error.code == code
        else:
            raise AssertionError("Expected HTTP error: " + path)
    assert "db" not in get("/api/health")
    report = {"status": "passed", "summary": summary, "roles_checked": len(checked), "roles": checked,
              "checks": ["independent source aggregation", "all role details", "daily trends", "all sorts", "HTTP errors"]}
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("HTTP verified: %s roles, all details, trends, sorts and error statuses" % len(checked))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--report", type=Path, default=ROOT / "outputs/m1/verification.json")
    args = parser.parse_args()
    verify(args.base.rstrip("/"), args.source, args.report)
