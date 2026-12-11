"""Player projections: fantasy points per NHL team game, plus injury availability.

Current state (see README build order):
  * Baseline = the CSG preseason file: season total / 82 = points per team game. That keeps the
    file's own allowance for missed games, and for goalies it already includes the chance he
    doesn't start.
  * The in-house baseline and the blend with this season's actual rates (work package 4) need the
    NHL per-game feed, which is not built yet. Until then `source` says "csg" for every player and
    players missing from the file project to zero (flagged as "no projection").
  * SHP, GWG and HAT are not in the CSG file, so skaters are slightly understated.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import duckdb

from dynasty.config import league_config
from dynasty.scoring import goalie_points, skater_points

TEAM_GAMES = 82


@dataclass(frozen=True)
class Projection:
    player_key: str
    points_per_game: float  # per NHL team game
    source: str  # "csg" or "none"


@dataclass(frozen=True)
class Injury:
    player_key: str
    status: str
    est_return: date | None
    report_date: date


def load_projections(con: duckdb.DuckDBPyConnection) -> dict[str, Projection]:
    rows = con.execute(
        """SELECT p.player_key, p.pos_group, e.stat, e.total
           FROM external_projections e JOIN players p USING (player_key) WHERE e.source = 'csg'"""
    ).fetchall()
    lines: dict[str, tuple[str, dict[str, float]]] = {}
    for key, group, stat, total in rows:
        lines.setdefault(key, (group, {}))[1][stat] = total
    scoring = league_config().scoring
    out = {}
    for key, (group, line) in lines.items():
        pts = goalie_points(line, scoring) if group == "G" else skater_points(line, scoring)
        out[key] = Projection(key, pts / TEAM_GAMES, "csg")
    return out


def load_injuries(con: duckdb.DuckDBPyConnection) -> dict[str, Injury]:
    """The current report only: the one with the newest report date."""
    rows = con.execute(
        """SELECT player_key, status, est_return_date, report_date FROM injuries
           WHERE report_date = (SELECT max(report_date) FROM injuries)"""
    ).fetchall()
    return {k: Injury(k, s, r, d) for k, s, r, d in rows}


def projection_for(projections: dict[str, Projection], key: str) -> Projection:
    return projections.get(key) or Projection(key, 0.0, "none")
