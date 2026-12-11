"""Replacement level and player value above it.

Value = (points per team game - replacement level for his group) x expected team games left,
with days he is expected to miss through injury counted as zero. Replacement for a group is the
best player at that group who is not on any fantasy roster.
"""

from __future__ import annotations

from dataclasses import dataclass

from dynasty.league_state import LeagueState
from dynasty.lineup import LineupSim


@dataclass
class PlayerValue:
    player_key: str
    name: str
    group: str
    nhl_team: str
    points_per_game: float
    games_left: float
    value_above_replacement: float
    group_rank: int
    projection_source: str


def replacement_levels(state: LeagueState, sim: LineupSim) -> dict[str, float]:
    owned = state.owner
    best: dict[str, float] = {"F": 0.0, "D": 0.0, "G": 0.0}
    for key, p in state.players.items():
        if key in owned or (p["team"] or "FA") == "FA":
            continue
        best[p["group"]] = max(best[p["group"]], sim.ppg(key))
    return best


def all_values(state: LeagueState, sim: LineupSim) -> dict[str, PlayerValue]:
    repl = replacement_levels(state, sim)
    out = {}
    for key, p in state.players.items():
        ppg = sim.ppg(key)
        games = float(sim.available(key).sum()) * _days_scale(state, sim)
        out[key] = PlayerValue(
            key,
            p["name"],
            p["group"],
            p["team"],
            round(ppg, 3),
            round(games, 1),
            round((ppg - repl[p["group"]]) * games, 1),
            0,
            state.projections[key].source if key in state.projections else "none",
        )
    for g in ("F", "D", "G"):
        ranked = sorted((v for v in out.values() if v.group == g), key=lambda v: -v.points_per_game)
        for i, v in enumerate(ranked, start=1):
            v.group_rank = i
    return out


def _days_scale(state: LeagueState, sim: LineupSim) -> float:
    """Simulated days may be a sample of the remaining days; scale counts back up."""
    from datetime import date

    end = date.fromisoformat(state.settings.projection.season_end)
    real_days = max(1, (end - state.today).days + 1)
    return real_days / len(sim.grid.dates)  # the grid may replay the window several times
