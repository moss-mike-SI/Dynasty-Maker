"""ESPN injury report: the JSON feed, and a saved CSV as the fallback."""

from __future__ import annotations

import csv
import io
import json
import urllib.request
from datetime import date
from pathlib import Path

import duckdb

from dynasty.identity import Resolver
from dynasty.ingest import IngestError, IngestResult, already_loaded, file_hash, log

SOURCE = "espn_injuries"
FEED_URL = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/injuries"
CSV_COLUMNS = [
    "Report_Date",
    "Team",
    "Player",
    "Pos",
    "Status",
    "Est_Return_Date",
    "Note_Date",
    "Note",
]


def _d(v: str | None) -> date | None:
    v = (v or "").strip()
    return date.fromisoformat(v[:10]) if v else None


def _load(
    con: duckdb.DuckDBPyConnection, rows: list[dict], digest: str, origin: str
) -> IngestResult:
    result = IngestResult(SOURCE)
    if already_loaded(con, SOURCE, digest):
        result.skipped = True
        return result
    con.execute("BEGIN")
    try:
        resolver = Resolver(con)
        out, errors = [], []
        for i, r in enumerate(rows, start=1):
            if not r.get("player") or not r.get("report_date"):
                errors.append(f"row {i}: missing player or report date")
                continue
            try:
                key = resolver.resolve(r["player"], r.get("team"), r.get("pos") or "F", "espn")
                out.append(
                    (
                        r["report_date"],
                        key,
                        r.get("team"),
                        r.get("status"),
                        r.get("return"),
                        r.get("note_date"),
                        r.get("note"),
                        origin,
                    )
                )
            except ValueError as e:
                errors.append(f"row {i} {r['player']}: {e}")
        if errors:
            raise IngestError(SOURCE, errors)
        dates = {o[0] for o in out}
        for d in dates:  # re-loading a report for the same day replaces it
            con.execute("DELETE FROM injuries WHERE report_date = ?", [d])
        con.executemany("INSERT INTO injuries VALUES (?, ?, ?, ?, ?, ?, ?, ?)", out)
        result.rows = len(out)
        log(con, SOURCE, digest, len(out), "ok", origin)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return result


def ingest_injuries_csv(con: duckdb.DuckDBPyConnection, path: Path) -> IngestResult:
    data = path.read_bytes()
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    missing = [c for c in CSV_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise IngestError(SOURCE, [f"missing columns {missing}"])
    rows = []
    for r in reader:
        try:
            rows.append(
                {
                    "report_date": _d(r["Report_Date"]),
                    "team": r["Team"].strip(),
                    "player": r["Player"].strip(),
                    "pos": r["Pos"].strip(),
                    "status": r["Status"].strip(),
                    "return": _d(r["Est_Return_Date"]),
                    "note_date": _d(r["Note_Date"]),
                    "note": (r.get("Note") or "").strip(),
                }
            )
        except ValueError as e:
            raise IngestError(SOURCE, [f"{r.get('Player')}: {e}"]) from e
    return _load(con, rows, file_hash(data), f"csv {path.name}")


def parse_feed(payload: dict, report_date: date) -> list[dict]:
    rows = []
    for team in payload.get("injuries", []):
        team_name = team.get("displayName") or team.get("team", {}).get("displayName", "")
        for inj in team.get("injuries", []):
            ath = inj.get("athlete", {})
            pos = ath.get("position", {})
            rows.append(
                {
                    "report_date": report_date,
                    "team": team_name,
                    "player": ath.get("displayName", ""),
                    "pos": pos.get("abbreviation", "F") if isinstance(pos, dict) else str(pos),
                    "status": inj.get("status", ""),
                    "return": _d((inj.get("details") or {}).get("returnDate")),
                    "note_date": _d(inj.get("date")),
                    "note": inj.get("shortComment") or inj.get("longComment") or "",
                }
            )
    return rows


def refresh_injuries(
    con: duckdb.DuckDBPyConnection, today: date | None = None, timeout: int = 30
) -> IngestResult:
    req = urllib.request.Request(FEED_URL, headers={"User-Agent": "dynasty-maker"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    rows = parse_feed(json.loads(data), today or date.today())
    return _load(con, rows, file_hash(data), "feed")


def current_report_date(con: duckdb.DuckDBPyConnection) -> date | None:
    return con.execute("SELECT max(report_date) FROM injuries").fetchone()[0]
