"""Turns a stat line into fantasy points under config/league.yaml."""

from __future__ import annotations

from collections.abc import Mapping

from dynasty.config import Scoring, league_config


def _points(line: Mapping[str, float | None], weights: Mapping[str, float]) -> float:
    return sum(weights[stat] * float(line.get(stat) or 0) for stat in weights)


def skater_points(line: Mapping[str, float | None], scoring: Scoring | None = None) -> float:
    """Keys: G, A, PPP, SHP, GWG, HAT, SOG, HIT, BLK. Missing stats count as zero."""
    return _points(line, (scoring or league_config().scoring).skater)


def goalie_points(line: Mapping[str, float | None], scoring: Scoring | None = None) -> float:
    """Keys: W, L, OTL, GA, SV, SO. Missing stats count as zero."""
    return _points(line, (scoring or league_config().scoring).goalie)


def points(line: Mapping[str, float | None], group: str, scoring: Scoring | None = None) -> float:
    return goalie_points(line, scoring) if group == "G" else skater_points(line, scoring)
