"""Trade evaluation, trade targets, free agents and drop candidates.

Trades are evaluated by recomputing both teams before and after (daily lineups, schedule and
injuries included), never by summing player values. Everything covers THIS SEASON ONLY and ignores
what a player is worth as a keeper.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from itertools import combinations

from dynasty.league import playoff_odds
from dynasty.league_state import LeagueState
from dynasty.lineup import LineupSim, make_grid

SEASON_ONLY_NOTE = "Covers the 2026-27 season only; ignores keeper value."


def trade_deadline_passed(state: LeagueState) -> bool:
    return (
        datetime.combine(state.today, datetime.min.time())
        >= state.league.transactions.trade_deadline
    )


def _goalies(state: LeagueState, keys: list[str]) -> int:
    return sum(1 for k in keys if state.players[k]["group"] == "G")


def _loss_order(sim: LineupSim, keys: list[str], protect: set[str]) -> list[str]:
    """Players ordered by how little the team loses without them (cheapest drop first)."""
    base = sim.run(keys).per_day
    return sorted(
        (k for k in keys if k not in protect),
        key=lambda k: base - sim.run([x for x in keys if x != k]).per_day,
    )


def make_legal(
    state: LeagueState, sim: LineupSim, keys: list[str], ir: list[str], protect: set[str]
) -> tuple[list[str], list[str], list[str]]:
    """Return (legal active roster, drops required, notes)."""
    keys = list(keys)
    drops: list[str] = []
    notes: list[str] = []
    max_g = state.league.roster.max_goalies
    while _goalies(state, keys + ir) > max_g:
        gs = [k for k in _loss_order(sim, keys, protect) if state.players[k]["group"] == "G"]
        if not gs:
            break
        keys.remove(gs[0])
        drops.append(gs[0])
    size = state.league.roster.active_size
    while len(keys) > size:
        d = _loss_order(sim, keys, protect)[0]
        keys.remove(d)
        drops.append(d)
    if len(keys) < size:
        notes.append(f"{size - len(keys)} open roster spot(s) to fill from free agents")
    return keys, drops, notes


@dataclass
class TradeSide:
    team_id: str
    team_name: str
    gives: list[str]
    gets: list[str]
    now_before: float
    now_after: float
    playoff_odds_before: float
    playoff_odds_after: float
    drops_required: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def delta(self) -> float:
        return round(self.now_after - self.now_before, 1)


@dataclass
class TradeResult:
    a: TradeSide
    b: TradeSide
    accept_likelihood: str
    closed: bool = False
    note: str = SEASON_ONLY_NOTE


def evaluate_trade(
    state: LeagueState,
    sim: LineupSim,
    team_a: str,
    a_gives: list[str],
    team_b: str,
    b_gives: list[str],
    with_odds: bool = True,
) -> TradeResult:
    ta, tb = state.teams[team_a], state.teams[team_b]
    for k in a_gives:
        if k not in ta.players + ta.ir:
            raise ValueError(f"{state.players.get(k, {}).get('name', k)} is not on {ta.name}")
    for k in b_gives:
        if k not in tb.players + tb.ir:
            raise ValueError(f"{state.players.get(k, {}).get('name', k)} is not on {tb.name}")
    new_a = [k for k in ta.players if k not in a_gives] + list(b_gives)
    new_b = [k for k in tb.players if k not in b_gives] + list(a_gives)
    ir_a = [k for k in ta.ir if k not in a_gives]
    ir_b = [k for k in tb.ir if k not in b_gives]
    new_a, drops_a, notes_a = make_legal(state, sim, new_a, ir_a, set(b_gives))
    new_b, drops_b, notes_b = make_legal(state, sim, new_b, ir_b, set(a_gives))

    def score(keys: list[str]) -> float:
        return round(sim.per_matchup(keys), 1)

    if with_odds:
        before = {t: score(state.teams[t].players) for t in state.teams}
    else:
        before = {team_a: score(ta.players), team_b: score(tb.players)}
    after = dict(before)
    after[team_a] = score(new_a)
    after[team_b] = score(new_b)
    if with_odds:
        ob, oa = playoff_odds(state, before), playoff_odds(state, after)
    else:
        ob = oa = {t: (0.0, 0.0) for t in state.teams}
    side_a = TradeSide(
        team_a,
        ta.name,
        list(a_gives),
        list(b_gives),
        before[team_a],
        after[team_a],
        round(ob[team_a][0], 3),
        round(oa[team_a][0], 3),
        drops_a,
        notes_a,
    )
    side_b = TradeSide(
        team_b,
        tb.name,
        list(b_gives),
        list(a_gives),
        before[team_b],
        after[team_b],
        round(ob[team_b][0], 3),
        round(oa[team_b][0], 3),
        drops_b,
        notes_b,
    )
    tol = state.settings.trades.get("fairness_tolerance", 2.0)
    d = side_b.delta
    likelihood = (
        "high" if d >= 1.0 else "medium" if d >= -0.5 else "low" if d >= -tol else "unlikely"
    )
    return TradeResult(side_a, side_b, likelihood, closed=trade_deadline_passed(state))


@dataclass
class TradeProposal:
    partner: str
    partner_name: str
    gives: list[str]
    gets: list[str]
    my_delta: float
    their_delta: float
    accept_likelihood: str
    partner_needs: list[str]
    result: TradeResult | None = None


def trade_targets(
    state: LeagueState,
    sim: LineupSim,
    team: str,
    need: str | None,
    weakest: dict[str, list[str]],
    limit: int = 6,
    per_team: int = 6,
) -> list[TradeProposal]:
    """1-for-1 and 2-for-1 offers that raise `team`'s points, at the `need` group or overall."""
    me = state.teams[team]
    # Two-stage search. Thousands of candidates are screened on a fast, coarse simulation; the
    # shortlist is then re-scored on the precise simulation (`sim`, different seed). Picking the
    # best of thousands noisy estimates favours lucky ones (the winner's curse); re-scoring on an
    # independent simulation removes that bias, so only real gains survive.
    precise = sim
    p = state.settings.projection
    sim = LineupSim(state, make_grid(state, days=p.screen_days, seed=p.seed + 101))
    base_me = sim.per_matchup(me.players)
    # Offers that cost the partner more than this many points per matchup are not suggested.
    # Between fairness_tolerance and this, offers are shown with accept_likelihood "unlikely".
    max_partner_loss = state.settings.trades.get("max_partner_loss", 3.0)
    # Managers judge a deal by the talent changing hands, not by our lineup maths. Only suggest
    # deals where what you give projects to at least this share of what you get (points per game).
    min_value_ratio = state.settings.trades.get("min_value_ratio", 0.9)
    # Smallest gain worth suggesting, about twice the run-to-run noise of a trade's gain
    # on the precise simulation (sd ~0.3 points per matchup).
    min_gain = state.settings.trades.get("min_gain", 0.5)

    def fair_value(give: list[str], get: list[str]) -> bool:
        return sum(sim.ppg(k) for k in give) >= min_value_ratio * sum(sim.ppg(k) for k in get)

    quick: list[tuple[float, str, list[str], list[str], float]] = []
    for tid, other in state.teams.items():
        if tid == team:
            continue
        base_them = sim.per_matchup(other.players)
        targets = [k for k in other.players if need is None or state.players[k]["group"] == need]
        targets = sorted(targets, key=lambda k: -sim.ppg(k))[:per_team]
        offers: list[list[str]] = [[k] for k in me.players]
        mine_sorted = sorted(me.players, key=lambda k: -sim.ppg(k))
        for t in targets[:3]:  # 2-for-1 consolidation for their best few
            for a, b in combinations(mine_sorted[:16], 2):
                if max(sim.ppg(a), sim.ppg(b)) < sim.ppg(t) <= sim.ppg(a) + sim.ppg(b):
                    offers.append([a, b])
        for t in targets:
            for give in offers:
                if len(give) == 2 and sim.ppg(t) <= max(sim.ppg(x) for x in give):
                    continue
                new_me = [k for k in me.players if k not in give] + [t]
                new_them = [k for k in other.players if k != t] + give
                d_me = sim.per_matchup(new_me) - base_me
                if d_me <= 0.3 or not fair_value(give, [t]):
                    continue
                d_them = sim.per_matchup(new_them) - base_them
                if d_them < -max_partner_loss - 1.0:
                    continue
                quick.append((d_me + 1.5 * d_them, tid, give, [t], d_them))
    quick.sort(key=lambda q: -q[0])
    out: list[TradeProposal] = []
    seen_targets: set[str] = set()
    per_partner: dict[str, int] = {}
    for _, tid, give, get, _ in quick[:60]:
        if get[0] in seen_targets or per_partner.get(tid, 0) >= 2:
            continue
        res = evaluate_trade(state, precise, team, give, tid, get, with_odds=False)
        if (
            res.a.delta < min_gain
            or res.b.delta < -max_partner_loss
            or res.a.delta + 1.5 * res.b.delta <= 0
        ):
            continue
        seen_targets.add(get[0])
        per_partner[tid] = per_partner.get(tid, 0) + 1
        out.append(
            TradeProposal(
                tid,
                state.teams[tid].name,
                give,
                get,
                res.a.delta,
                res.b.delta,
                res.accept_likelihood,
                weakest.get(tid, []),
            )
        )
        if len(out) >= limit:
            break
    for prop in out[:3]:  # playoff odds only for the top few (it is the slow part)
        prop.result = evaluate_trade(state, precise, team, prop.gives, prop.partner, prop.gets)
    return out


@dataclass
class FreeAgentMove:
    add: str
    drop: str | None
    gain_this_matchup: float
    gain_rest_of_season: float


def week_sim(state: LeagueState, start: date | None = None) -> LineupSim:
    start = start or state.today
    return LineupSim(state, make_grid(state, start, start + timedelta(days=6)))


def free_agents(
    state: LeagueState,
    sim: LineupSim,
    team: str,
    position: str | None = None,
    limit: int = 8,
    pool: int = 40,
) -> list[FreeAgentMove]:
    me = state.teams[team]
    owned = state.owner
    wk = week_sim(state)
    cands = [
        k
        for k, p in state.players.items()
        if k not in owned
        and (p["team"] or "FA") != "FA"
        and (position is None or p["group"] == position)
    ]
    cands = sorted(cands, key=lambda k: -sim.ppg(k))[:pool]
    base_wk, base_ros = wk.per_matchup(me.players), sim.per_matchup(me.players)
    full = len(me.players) >= state.league.roster.active_size
    moves = []
    for fa in cands:
        is_g = state.players[fa]["group"] == "G"
        need_g_drop = (
            is_g and _goalies(state, me.players + me.ir) >= state.league.roster.max_goalies
        )
        options = (
            [None]
            if not full and not need_g_drop
            else [k for k in me.players if not need_g_drop or state.players[k]["group"] == "G"]
        )
        best = None
        for drop in options:
            new = [k for k in me.players if k != drop] + [fa]
            g_ros = sim.per_matchup(new) - base_ros
            if best is None or g_ros > best[1]:
                best = (drop, g_ros, new)
        if best is None:
            continue
        drop, g_ros, new = best
        g_wk = wk.per_matchup(new) - base_wk
        if g_ros > 0.05 or g_wk > 0.05:
            moves.append(FreeAgentMove(fa, drop, round(g_wk, 1), round(g_ros, 1)))
    moves.sort(key=lambda m: -(m.gain_rest_of_season + m.gain_this_matchup))
    return moves[:limit]


@dataclass
class DropCandidate:
    player_key: str
    loss_per_matchup: float
    start_share: float


def drop_candidates(
    state: LeagueState, sim: LineupSim, team: str, limit: int = 6
) -> list[DropCandidate]:
    keys = state.teams[team].players
    res = sim.run(keys)
    base = res.per_day
    mult = 7 * state.league.schedule.matchup_length_weeks
    out = [
        DropCandidate(
            k,
            round((base - sim.run([x for x in keys if x != k]).per_day) * mult, 2),
            round(res.start_share.get(k, 0.0), 2),
        )
        for k in keys
    ]
    return sorted(out, key=lambda d: d.loss_per_matchup)[:limit]
