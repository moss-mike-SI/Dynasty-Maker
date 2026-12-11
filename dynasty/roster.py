"""Roster strength for one team: now_score, depth_score, position breakdown.

now_score   expected fantasy points per matchup over the rest of the season (daily lineups,
            schedule and injuries included).
depth_score expected points per matchup after losing one regular starter, averaged over the
            starters. Close to now_score = good depth; far below it = top-heavy roster.
"""

from __future__ import annotations

from dataclasses import dataclass

from dynasty.league_state import LeagueState
from dynasty.lineup import LineupSim


@dataclass
class RosterStrength:
    team_id: str
    now_score: float
    depth_score: float
    by_group: dict[str, float]  # points per matchup
    starters: list[str]  # regular starters (start share >= 50%)


def strength(
    state: LeagueState, sim: LineupSim, team_id: str, players: list[str] | None = None
) -> RosterStrength:
    keys = list(players if players is not None else state.teams[team_id].players)
    res = sim.run(keys)
    mult = 7 * state.league.schedule.matchup_length_weeks
    starters = [
        k
        for k, s in sorted(res.start_share.items(), key=lambda kv: -kv[1] * sim.ppg(kv[0]))
        if s >= 0.5
    ]
    losses = [sim.run([k for k in keys if k != s]).per_day for s in starters]
    depth = (sum(losses) / len(losses)) if losses else res.per_day
    return RosterStrength(
        team_id,
        round(res.per_day * mult, 1),
        round(depth * mult, 1),
        {g: round(v * mult, 1) for g, v in res.by_group.items()},
        starters,
    )
