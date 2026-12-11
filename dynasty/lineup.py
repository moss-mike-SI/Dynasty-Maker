"""Schedule-aware daily lineups: who starts on each day.

Each simulated day, every NHL team either plays or not, and each fantasy roster starts its best
available players who have a game: 2 G, 9 F, 5 D, then the best remaining skater at UTIL.
Injured players are unavailable before their expected return date; IR players never start.

Until the NHL schedule is loaded (work package 2), whether a team plays on a day is drawn with
probability `projection.team_game_probability` from a fixed seed, so results are deterministic.
The same simulated days are used for every roster, so comparisons between rosters and between
before/after a trade are like-for-like.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from dynasty.league_state import LeagueState
from dynasty.projections import projection_for

GROUP_ORDER = ("G", "D", "F")


@dataclass
class DayGrid:
    dates: list[date]
    plays: np.ndarray  # (days, nhl_teams) bool
    team_index: dict[str, int]


def make_grid(
    state: LeagueState,
    start: date | None = None,
    end: date | None = None,
    days: int | None = None,
    seed: int | None = None,
) -> DayGrid:
    """Simulated game days for the window [start, end].

    The window is replayed as many independent "seasons" as needed to reach `days` simulated
    days (default `projection.simulated_days`), so the noise from the simulated schedule shrinks
    as 1/sqrt(days). Every roster is scored on the same grid (common random numbers).
    """
    s = state.settings.projection
    start = start or state.today
    end = end or date.fromisoformat(s.season_end)
    target = days or s.simulated_days
    n_days = max(1, (end - start).days + 1)
    replicas = max(1, -(-target // n_days))  # ceiling division
    dates = [start + timedelta(days=i) for i in range(n_days)] * replicas
    teams = sorted({p["team"] or "FA" for p in state.players.values()})
    rng = np.random.default_rng(s.seed if seed is None else seed)
    plays = rng.random((len(dates), len(teams))) < s.team_game_probability
    if "FA" in teams:
        plays[:, teams.index("FA")] = False  # unsigned players never play
    return DayGrid(dates, plays, {t: i for i, t in enumerate(teams)})


@dataclass
class LineupResult:
    per_day: float  # expected fantasy points per day
    by_group: dict[str, float]  # per day, F/D/G (UTIL counted in F or D)
    start_share: dict[str, float]  # player_key -> share of team games he started


class LineupSim:
    def __init__(self, state: LeagueState, grid: DayGrid | None = None):
        self.state = state
        self.grid = grid or make_grid(state)
        self.slots = state.league.roster.slots
        self._avail: dict[str, np.ndarray] = {}
        self._cache: dict[frozenset, LineupResult] = {}

    def ppg(self, key: str) -> float:
        return projection_for(self.state.projections, key).points_per_game

    def available(self, key: str) -> np.ndarray:
        """(days,) bool: player's NHL team plays and he is not out injured."""
        if key not in self._avail:
            p = self.state.players.get(key, {"team": "FA"})
            col = self.grid.team_index.get(p["team"] or "FA")
            play = (
                self.grid.plays[:, col] if col is not None else np.zeros(len(self.grid.dates), bool)
            )
            inj = self.state.injuries.get(key)
            if inj is not None:
                ret = inj.est_return or date.max
                healthy = np.array([d >= ret for d in self.grid.dates])
                play = play & healthy
            self._avail[key] = play
        return self._avail[key]

    def run(self, keys: list[str]) -> LineupResult:
        fk = frozenset(keys)
        if fk in self._cache:
            return self._cache[fk]
        keys = sorted(keys, key=lambda k: -self.ppg(k))
        n_days = len(self.grid.dates)
        if not keys:
            return LineupResult(0.0, {g: 0.0 for g in GROUP_ORDER}, {})
        ppg = np.array([self.ppg(k) for k in keys])
        groups = np.array([self.state.players.get(k, {"group": "F"})["group"] for k in keys])
        active = np.stack([self.available(k) for k in keys], axis=1)  # (days, players)
        start = np.zeros_like(active)
        for g in GROUP_ORDER:
            m = active & (groups == g)
            start |= m & (np.cumsum(m, axis=1) <= self.slots.get(g, 0))
        util_slots = self.slots.get("UTIL", 0)
        if util_slots:
            rem = active & ~start & (groups != "G")
            start |= rem & (np.cumsum(rem, axis=1) <= util_slots)
        pts = start * ppg
        by_group = {g: float(pts[:, groups == g].sum() / n_days) for g in GROUP_ORDER}
        games = active.sum(axis=0)
        share = {
            k: float(start[:, i].sum() / games[i]) if games[i] else 0.0 for i, k in enumerate(keys)
        }
        res = LineupResult(float(pts.sum() / n_days), by_group, share)
        self._cache[fk] = res
        return res

    def per_matchup(self, keys: list[str]) -> float:
        return self.run(keys).per_day * 7 * self.state.league.schedule.matchup_length_weeks
