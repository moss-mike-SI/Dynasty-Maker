"""Everything the engine needs, read once from DuckDB: players, projections, injuries, rosters."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date

import duckdb

from dynasty.config import REPO_ROOT, LeagueConfig, Settings, league_config, settings
from dynasty.projections import Injury, Projection, load_injuries, load_projections


@dataclass
class FantasyTeam:
    team_id: str
    name: str
    wins: int = 0
    losses: int = 0
    ties: int = 0
    players: list[str] = field(default_factory=list)  # active (not IR)
    ir: list[str] = field(default_factory=list)


@dataclass
class LeagueState:
    today: date
    league: LeagueConfig
    settings: Settings
    players: dict[str, dict]  # key -> {name, group, team}
    projections: dict[str, Projection]
    injuries: dict[str, Injury]
    teams: dict[str, FantasyTeam]
    matchups: list[tuple[int, str, str, float | None, float | None]]
    snapshot_date: date | None
    weights_version: str
    projections_file_date: date | None

    @property
    def owner(self) -> dict[str, str]:
        out = {}
        for t in self.teams.values():
            for k in t.players + t.ir:
                out[k] = t.team_id
        return out

    def team_id(self, ref: str) -> str:
        """Accept a team id or a (case-insensitive, partial) team name."""
        if ref in self.teams:
            return ref
        low = ref.strip().lower()
        exact = [t.team_id for t in self.teams.values() if t.name.lower() == low]
        if exact:
            return exact[0]
        part = [t.team_id for t in self.teams.values() if low and low in t.name.lower()]
        if len(part) == 1:
            return part[0]
        raise KeyError(
            f"Unknown team {ref!r}. Teams: {', '.join(t.name for t in self.teams.values())}"
        )


def weights_version() -> str:
    cur = REPO_ROOT / "weights" / "current.json"
    try:
        return json.loads(cur.read_text(encoding="utf-8")).get("version", "unfitted")
    except (FileNotFoundError, json.JSONDecodeError):
        return "unfitted"


def load_state(con: duckdb.DuckDBPyConnection, today: date | None = None) -> LeagueState:
    players = {
        k: {"name": n, "group": g, "team": t or ""}
        for k, n, g, t in con.execute(
            "SELECT player_key, name, pos_group, nhl_team FROM players"
        ).fetchall()
    }
    snap = con.execute("SELECT max(snapshot_date) FROM fantasy_teams").fetchone()[0]
    teams: dict[str, FantasyTeam] = {}
    if snap:
        for tid, name, w, l_, t in con.execute(
            "SELECT team_id, name, wins, losses, ties FROM fantasy_teams "
            "WHERE snapshot_date = ? ORDER BY team_id",
            [snap],
        ).fetchall():
            teams[tid] = FantasyTeam(tid, name, w, l_, t)
        for tid, key, slot in con.execute(
            "SELECT team_id, player_key, slot FROM roster_entries WHERE snapshot_date = ?", [snap]
        ).fetchall():
            (teams[tid].ir if slot == "IR" else teams[tid].players).append(key)
    file_date = con.execute(
        "SELECT max(file_date) FROM external_projections WHERE source='csg'"
    ).fetchone()[0]
    return LeagueState(
        today=today or date.today(),
        league=league_config(),
        settings=settings(),
        players=players,
        projections=load_projections(con),
        injuries=load_injuries(con),
        teams=teams,
        matchups=con.execute(
            "SELECT week, team_a, team_b, score_a, score_b FROM matchups ORDER BY week"
        ).fetchall(),
        snapshot_date=snap,
        weights_version=weights_version(),
        projections_file_date=file_date,
    )
