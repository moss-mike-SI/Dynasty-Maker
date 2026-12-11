"""League tables from CSV: the fixture league, your own typed-in league, and the ESPN fallback.

A league folder holds:
  teams.csv     team_id, name [, wins, losses, ties]
  rosters.csv   team_id, player, pos [, nhl_team, slot]
                pos: F/C/LW/RW, D or G. slot IR marks injured reserve.
  matchups.csv  (optional) week, team_a, team_b [, score_a, score_b]   blank scores = not played yet
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import duckdb

from dynasty.identity import Resolver
from dynasty.ingest import IngestError, IngestResult, already_loaded, file_hash, log, num

SOURCE = "league_csv"


def _read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [
            {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
            for r in csv.DictReader(f)
        ]


def ingest_league(
    con: duckdb.DuckDBPyConnection, folder: Path, snapshot: date | None = None
) -> IngestResult:
    snapshot = snapshot or date.today()
    files = [folder / "teams.csv", folder / "rosters.csv"]
    for f in files:
        if not f.exists():
            raise IngestError(SOURCE, [f"{f.name} not found in {folder}"])
    match_file = folder / "matchups.csv"
    blob = b"".join(f.read_bytes() for f in files + ([match_file] if match_file.exists() else []))
    digest = file_hash(blob + snapshot.isoformat().encode())
    result = IngestResult(SOURCE)
    if already_loaded(con, SOURCE, digest):
        result.skipped = True
        return result

    teams = _read(files[0])
    rosters = _read(files[1])
    matchups = _read(match_file) if match_file.exists() else []
    errors: list[str] = []
    team_ids = set()
    for i, t in enumerate(teams, start=2):
        if not t.get("team_id") or not t.get("name"):
            errors.append(f"teams.csv line {i}: team_id and name are required")
        elif t["team_id"] in team_ids:
            errors.append(f"teams.csv line {i}: duplicate team_id {t['team_id']}")
        team_ids.add(t.get("team_id"))

    con.execute("BEGIN")
    try:
        resolver = Resolver(con)
        entries, seen = [], {}
        for i, r in enumerate(rosters, start=2):
            if r.get("team_id") not in team_ids:
                errors.append(f"rosters.csv line {i}: unknown team_id {r.get('team_id')!r}")
                continue
            if not r.get("player") or not r.get("pos"):
                errors.append(f"rosters.csv line {i}: player and pos are required")
                continue
            try:
                key = resolver.resolve(r["player"], r.get("nhl_team") or None, r["pos"], "league")
            except ValueError as e:
                errors.append(f"rosters.csv line {i}: {e}")
                continue
            if key in seen:
                errors.append(f"rosters.csv line {i}: {r['player']} is already on {seen[key]}")
                continue
            seen[key] = r["team_id"]
            entries.append((snapshot, r["team_id"], key, (r.get("slot") or "").upper() or "ACTIVE"))
        for i, m in enumerate(matchups, start=2):
            if m.get("team_a") not in team_ids or m.get("team_b") not in team_ids:
                errors.append(f"matchups.csv line {i}: unknown team")
        if errors:
            raise IngestError(SOURCE, errors)

        con.execute("DELETE FROM fantasy_teams WHERE snapshot_date = ?", [snapshot])
        con.execute("DELETE FROM roster_entries WHERE snapshot_date = ?", [snapshot])
        con.executemany(
            "INSERT INTO fantasy_teams VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    snapshot,
                    t["team_id"],
                    t["name"],
                    int(num(t.get("wins")) or 0),
                    int(num(t.get("losses")) or 0),
                    int(num(t.get("ties")) or 0),
                )
                for t in teams
            ],
        )
        con.executemany("INSERT INTO roster_entries VALUES (?, ?, ?, ?)", entries)
        if matchups:
            con.execute("DELETE FROM matchups")
            con.executemany(
                "INSERT INTO matchups VALUES (?, ?, ?, ?, ?)",
                [
                    (
                        int(m["week"]),
                        m["team_a"],
                        m["team_b"],
                        num(m.get("score_a")),
                        num(m.get("score_b")),
                    )
                    for m in matchups
                ],
            )
        result.rows = len(entries)
        log(con, SOURCE, digest, len(entries), "ok", str(folder))
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return result
