"""Versus the field: ranks, win probability, season simulation, tiers."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from dynasty.league_state import LeagueState
from dynasty.lineup import LineupSim
from dynasty.roster import RosterStrength, strength

# Week-to-week spread of a team's fantasy score: sd = sqrt(SCORE_VARIANCE_FACTOR * mean).
# A placeholder until work package 4 fits it from real matchups; kept here so it is in one place.
SCORE_VARIANCE_FACTOR = 6.0


@dataclass
class TeamStanding:
    team_id: str
    name: str
    wins: int
    losses: int
    ties: int
    now_score: float
    depth_score: float
    now_rank: int = 0
    depth_rank: int = 0
    playoff_odds: float = 0.0
    projected_wins: float = 0.0
    tier: str = ""
    by_group: dict[str, float] = field(default_factory=dict)
    group_ranks: dict[str, int] = field(default_factory=dict)
    weakest_groups: list[str] = field(default_factory=list)


def score_sd(mean: float) -> float:
    return math.sqrt(max(mean, 1.0) * SCORE_VARIANCE_FACTOR)


def win_probability(mean_a: float, mean_b: float) -> float:
    sd = math.sqrt(score_sd(mean_a) ** 2 + score_sd(mean_b) ** 2)
    return 0.5 * (1 + math.erf((mean_a - mean_b) / (sd * math.sqrt(2))))


def remaining_schedule(state: LeagueState, seed: int) -> list[list[tuple[str, str]]]:
    """Weeks of (team_a, team_b) still to play: matchups.csv if loaded, else random pairings."""
    unplayed = [(w, a, b) for w, a, b, sa, sb in state.matchups if sa is None or sb is None]
    if unplayed:
        weeks: dict[int, list[tuple[str, str]]] = {}
        for w, a, b in unplayed:
            weeks.setdefault(w, []).append((a, b))
        return [weeks[w] for w in sorted(weeks)]
    played = max((t.wins + t.losses + t.ties for t in state.teams.values()), default=0)
    left = max(0, state.league.schedule.regular_season_matchups - played)
    ids = sorted(state.teams)
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(left):
        order = list(rng.permutation(ids))
        out.append([(order[i], order[i + 1]) for i in range(0, len(order) - 1, 2)])
    return out


def playoff_odds(
    state: LeagueState, means: dict[str, float], sims: int = 2000, seed: int | None = None
) -> dict[str, tuple[float, float]]:
    """{team_id: (playoff odds, projected wins)} from a seeded simulation of what is left."""
    seed = state.settings.projection.seed if seed is None else seed
    ids = sorted(state.teams)
    idx = {t: i for i, t in enumerate(ids)}
    weeks = remaining_schedule(state, seed)
    rng = np.random.default_rng(seed)
    wins = np.tile(
        np.array([state.teams[t].wins + 0.5 * state.teams[t].ties for t in ids], float), (sims, 1)
    )
    mu = np.array([means[t] for t in ids])
    sd = np.array([score_sd(m) for m in mu])
    for week in weeks:
        scores = rng.normal(mu, sd, size=(sims, len(ids)))
        for a, b in week:
            ia, ib = idx[a], idx[b]
            a_wins = scores[:, ia] > scores[:, ib]
            wins[:, ia] += a_wins
            wins[:, ib] += ~a_wins
    # seeding: wins, then a tiny seeded tiebreak (head-to-head needs the real schedule)
    tb = wins + rng.random(wins.shape) * 1e-3
    k = state.league.schedule.playoff_teams
    top = np.argsort(-tb, axis=1)[:, :k]
    made = np.zeros(len(ids))
    for i in range(len(ids)):
        made[i] = (top == i).any(axis=1).mean()
    return {t: (float(made[idx[t]]), float(wins[:, idx[t]].mean())) for t in ids}


def tier(state: LeagueState, odds: float) -> str:
    t = state.settings.tiers
    if odds >= t.contender_min_playoff_odds:
        return "contender"
    if odds <= t.rebuild_max_playoff_odds:
        return "rebuild"
    return "bubble"


def league_table(state: LeagueState, sim: LineupSim) -> list[TeamStanding]:
    strengths: dict[str, RosterStrength] = {t: strength(state, sim, t) for t in state.teams}
    odds = playoff_odds(state, {t: s.now_score for t, s in strengths.items()})
    rows = []
    for tid, t in state.teams.items():
        s = strengths[tid]
        rows.append(
            TeamStanding(
                tid,
                t.name,
                t.wins,
                t.losses,
                t.ties,
                s.now_score,
                s.depth_score,
                playoff_odds=round(odds[tid][0], 3),
                projected_wins=round(odds[tid][1], 1),
                by_group=s.by_group,
            )
        )
    for attr, rank_attr in (("now_score", "now_rank"), ("depth_score", "depth_rank")):
        for i, r in enumerate(sorted(rows, key=lambda r: -getattr(r, attr)), start=1):
            setattr(r, rank_attr, i)
    for g in ("F", "D", "G"):
        for i, r in enumerate(sorted(rows, key=lambda r: -r.by_group[g]), start=1):
            r.group_ranks[g] = i
    for r in rows:
        r.tier = tier(state, r.playoff_odds)
        r.weakest_groups = sorted(("F", "D", "G"), key=lambda g: -r.group_ranks[g])[:2]
    return sorted(rows, key=lambda r: r.now_rank)
