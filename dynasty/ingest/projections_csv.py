"""Preseason projections file (CSG Fantasy Hockey Spreadsheet export)."""

from __future__ import annotations

import csv
import io
from datetime import date
from pathlib import Path

import duckdb

from dynasty.identity import Resolver
from dynasty.ingest import IngestError, IngestResult, already_loaded, file_hash, log, num
from dynasty.scoring import goalie_points, skater_points

SOURCE = "csg"
REQUIRED = ["Player", "Team", "Pos", "League_Proj_FPts"]
SKATER_STATS = ["G", "A", "PPP", "SOG", "HIT", "BLK"]
GOALIE_STATS = ["W", "L", "OTL", "GA", "SV", "SO"]


def ingest_projections(
    con: duckdb.DuckDBPyConnection,
    path: Path,
    file_date: date | None = None,
    check_tolerance: float = 0.01,
) -> IngestResult:
    data = path.read_bytes()
    digest = file_hash(data)
    result = IngestResult(SOURCE)
    if already_loaded(con, SOURCE, digest):
        result.skipped = True
        return result
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
    if missing:
        raise IngestError(SOURCE, [f"missing columns {missing}"])
    file_date = file_date or date.fromtimestamp(path.stat().st_mtime)

    con.execute("BEGIN")
    try:
        resolver = Resolver(con)
        rows: list[tuple] = []
        errors: list[str] = []
        for line_no, row in enumerate(reader, start=2):
            name = (row.get("Player") or "").strip()
            pos = (row.get("League_Slot") or row.get("Pos") or "").strip()
            if not name or not pos:
                errors.append(f"line {line_no}: missing player or position")
                continue
            group = (
                "G"
                if pos.upper().startswith("G")
                else ("D" if pos.upper().startswith("D") else "F")
            )
            stats = GOALIE_STATS if group == "G" else SKATER_STATS
            try:
                line = {s: num(row.get(s)) for s in stats}
                expected = num(row.get("League_Proj_FPts"))
            except ValueError as e:
                errors.append(f"line {line_no}: {e}")
                continue
            pts = goalie_points(line) if group == "G" else skater_points(line)
            if expected is not None and abs(pts - expected) > check_tolerance:
                errors.append(
                    f"line {line_no} {name}: recomputed {pts:.2f} "
                    f"!= League_Proj_FPts {expected:.2f}"
                )
                continue
            team = (row.get("Team") or "").strip()
            # the file's team is stale: use it only for a brand-new player, never to overwrite
            key = resolver.resolve(
                name, None if team.upper() == "FA" else team, group, SOURCE, update_team=False
            )
            for s, v in line.items():
                rows.append((SOURCE, digest, file_date, key, s, v or 0.0))
        if errors:
            raise IngestError(SOURCE, errors)
        con.execute("DELETE FROM external_projections WHERE source = ?", [SOURCE])
        con.executemany("INSERT INTO external_projections VALUES (?, ?, ?, ?, ?, ?)", rows)
        result.rows = len({r[3] for r in rows})
        log(con, SOURCE, digest, result.rows, "ok", f"file {path.name}")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return result
