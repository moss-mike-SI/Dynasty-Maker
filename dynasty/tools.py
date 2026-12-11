"""The functions the agent and the API call. Nothing else may hold GM logic.

Every tool takes a pydantic input model and returns a pydantic output model. Every output is stamped
with `as_of` and `weights_version`. Player and team arguments accept names (resolved here) or keys.
"""

from __future__ import annotations

import threading
from datetime import date
from typing import Literal

import duckdb
from pydantic import BaseModel, Field

from dynasty import trades as T
from dynasty.config import env
from dynasty.db import connect
from dynasty.identity import normalise
from dynasty.league import TeamStanding, win_probability
from dynasty.league import league_table as _league_table
from dynasty.league_state import LeagueState, load_state
from dynasty.lineup import DayGrid, LineupSim
from dynasty.valuation import PlayerValue, all_values

Group = Literal["F", "D", "G"]


# ---------------------------------------------------------------------------------------------
# Engine context: built once per data version and reused by every tool call.


MY_TEAM_WORDS = {"", "me", "my", "mine", "my team", "myself", "self", "you", "user", "default"}


class Engine:
    def __init__(self, con: duckdb.DuckDBPyConnection, today: date | None = None):
        self.con = con
        self.state: LeagueState = load_state(con, today)
        if not self.state.teams:
            raise ToolError("No league loaded yet. Run `dynasty ingest league <folder>` first.")
        self.sim = LineupSim(self.state)
        self.table: list[TeamStanding] = _league_table(self.state, self.sim)
        self.by_id = {r.team_id: r for r in self.table}
        self.values: dict[str, PlayerValue] = all_values(self.state, self.sim)
        self.weakest = {r.team_id: r.weakest_groups for r in self.table}

    # -- name resolution ---------------------------------------------------------------------
    def team(self, ref: str | None) -> str:
        if ref is not None and str(ref).strip().lower() in MY_TEAM_WORDS:
            ref = None
        ref = ref or env().dynasty_my_team_id
        if not ref:
            raise ToolError("No team given and DYNASTY_MY_TEAM_ID is not set in .env")
        try:
            return self.state.team_id(str(ref))
        except KeyError as e:
            raise ToolError(str(e.args[0])) from e

    def player(self, ref: str) -> str:
        if ref in self.state.players:
            return ref
        n = normalise(ref)
        exact = [k for k, p in self.state.players.items() if normalise(p["name"]) == n]
        if len(exact) == 1:
            return exact[0]
        part = exact or [
            k for k, p in self.state.players.items() if n and n in normalise(p["name"])
        ]
        if len(part) == 1:
            return part[0]
        if not part:
            raise ToolError(f"No player matches {ref!r}. Use find_player to search.")
        names = ", ".join(f"{self.state.players[k]['name']} ({k})" for k in part[:8])
        raise ToolError(f"{ref!r} matches several players: {names}. Use the player_key.")

    def name(self, key: str) -> str:
        return self.state.players[key]["name"]


class ToolError(ValueError):
    pass


_lock = threading.Lock()
_engine: Engine | None = None
_engine_tag: tuple | None = None
_con: duckdb.DuckDBPyConnection | None = None


def set_connection(con: duckdb.DuckDBPyConnection | None, today: date | None = None) -> None:
    """Tests and the API can point the tools at a specific database (and date)."""
    global _con, _engine, _engine_tag, _today
    _con, _engine, _engine_tag, _today = con, None, None, today


_today: date | None = None


def engine() -> Engine:
    global _engine, _engine_tag, _con
    with _lock:
        if _con is None:
            _con = connect()
        tag = _con.execute(
            "SELECT count(*), max(loaded_at) FROM ingest_log WHERE outcome = 'ok'"
        ).fetchone()
        tag = (tag, _today or date.today())
        if _engine is None or tag != _engine_tag:
            _engine = Engine(_con, _today)
            _engine_tag = tag
        return _engine


class Stamped(BaseModel):
    as_of: date | None = Field(None, description="Date of the newest data used")
    weights_version: str = "unfitted"


def _stamp(e: Engine) -> dict:
    s = e.state
    dates = [
        d
        for d in (
            s.snapshot_date,
            s.projections_file_date,
            max((i.report_date for i in s.injuries.values()), default=None),
        )
        if d
    ]
    return {"as_of": max(dates) if dates else None, "weights_version": s.weights_version}


class PlayerRef(BaseModel):
    player_key: str
    name: str
    group: str
    nhl_team: str
    points_per_game: float = Field(description="Projected fantasy points per NHL team game")
    injury: str | None = Field(
        None, description="Status and estimated return date (an estimate), if injured"
    )


def _pref(e: Engine, key: str) -> PlayerRef:
    p = e.state.players[key]
    inj = e.state.injuries.get(key)
    return PlayerRef(
        player_key=key,
        name=p["name"],
        group=p["group"],
        nhl_team=p["team"],
        points_per_game=round(e.sim.ppg(key), 2),
        injury=f"{inj.status}, est. return {inj.est_return or 'unknown'} (estimate)"
        if inj
        else None,
    )


# ---------------------------------------------------------------------------------------------
# data_status


class DataStatusIn(BaseModel):
    pass


class DataStatusOut(Stamped):
    league_snapshot: date | None
    projections_source: str
    projections_file_date: date | None
    injury_report_date: date | None
    last_ingests: list[str]
    days_to_trade_deadline: int
    warnings: list[str]


def data_status(_: DataStatusIn | None = None) -> DataStatusOut:
    e = engine()
    s = e.state
    inj_date = max((i.report_date for i in s.injuries.values()), default=None)
    rows = e.con.execute(
        "SELECT source, rows_loaded, outcome, loaded_at FROM ingest_log "
        "ORDER BY loaded_at DESC LIMIT 6"
    ).fetchall()
    warnings = []
    stale = s.settings.stale_after_days
    if inj_date and (s.today - inj_date).days > stale.get("injuries", 2):
        warnings.append(
            f"Injury report is from {inj_date}, older than {stale.get('injuries', 2)} days."
        )
    if s.snapshot_date and (s.today - s.snapshot_date).days > stale.get("espn_league", 2):
        warnings.append(
            f"League rosters are from {s.snapshot_date}; reload them if moves were made since."
        )
    warnings.append(
        "Projections are the CSG preseason file only; "
        "this season's actual stats are not blended in yet."
    )
    if s.weights_version == "unfitted":
        warnings.append("Weights are unfitted placeholders (work package 4 not built).")
    size, max_g = s.league.roster.active_size, s.league.roster.max_goalies
    for t in s.teams.values():
        if len(t.players) > size:
            warnings.append(
                f"{t.name} has {len(t.players)} active players (max {size}); mark IR players."
            )
        goalies = sum(1 for k in t.players + t.ir if s.players[k]["group"] == "G")
        if goalies > max_g:
            warnings.append(f"{t.name} has {goalies} goalies (max {max_g}).")
    deadline = s.league.transactions.trade_deadline
    return DataStatusOut(
        **_stamp(e),
        league_snapshot=s.snapshot_date,
        projections_source="CSG Fantasy Hockey Spreadsheet (u/CanadianSandGoggles)",
        projections_file_date=s.projections_file_date,
        injury_report_date=inj_date,
        last_ingests=[f"{src}: {n} rows, {out}, {at:%Y-%m-%d %H:%M}" for src, n, out, at in rows],
        days_to_trade_deadline=(deadline.date() - s.today).days,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------------------------
# league_table


class LeagueTableIn(BaseModel):
    pass


class LeagueRow(BaseModel):
    team_id: str
    name: str
    record: str
    now_score: float = Field(description="Expected fantasy points per matchup, rest of season")
    now_rank: int
    depth_rank: int
    playoff_odds: float
    projected_wins: float
    tier: str


class LeagueTableOut(Stamped):
    teams: list[LeagueRow]


def league_table(_: LeagueTableIn | None = None) -> LeagueTableOut:
    e = engine()
    return LeagueTableOut(
        **_stamp(e),
        teams=[
            LeagueRow(
                team_id=r.team_id,
                name=r.name,
                record=f"{r.wins}-{r.losses}-{r.ties}",
                now_score=r.now_score,
                now_rank=r.now_rank,
                depth_rank=r.depth_rank,
                playoff_odds=r.playoff_odds,
                projected_wins=r.projected_wins,
                tier=r.tier,
            )
            for r in e.table
        ],
    )


# ---------------------------------------------------------------------------------------------
# team_report


class TeamIn(BaseModel):
    team: str | None = Field(None, description="Team name or id; defaults to my team")


class GroupLine(BaseModel):
    group: str
    points_per_matchup: float
    league_rank: int


class TeamReportOut(Stamped):
    team_id: str
    name: str
    record: str
    now_score: float
    now_rank: int
    depth_score: float
    depth_rank: int
    playoff_odds: float
    tier: str
    groups: list[GroupLine]
    strengths: list[str]
    weaknesses: list[str]
    injured: list[PlayerRef]
    top_players: list[PlayerRef]
    ir: list[PlayerRef]


def team_report(inp: TeamIn) -> TeamReportOut:
    e = engine()
    tid = e.team(inp.team)
    r = e.by_id[tid]
    t = e.state.teams[tid]
    groups = [
        GroupLine(group=g, points_per_matchup=r.by_group[g], league_rank=r.group_ranks[g])
        for g in ("F", "D", "G")
    ]
    order = sorted(groups, key=lambda x: x.league_rank)
    return TeamReportOut(
        **_stamp(e),
        team_id=tid,
        name=r.name,
        record=f"{r.wins}-{r.losses}-{r.ties}",
        now_score=r.now_score,
        now_rank=r.now_rank,
        depth_score=r.depth_score,
        depth_rank=r.depth_rank,
        playoff_odds=r.playoff_odds,
        tier=r.tier,
        groups=groups,
        strengths=[f"{g.group} (rank {g.league_rank} of {len(e.table)})" for g in order[:1]],
        weaknesses=[
            f"{g.group} (rank {g.league_rank} of {len(e.table)})" for g in order[-2:][::-1]
        ],
        injured=[
            _pref(e, k)
            for k in t.players + t.ir
            if k in e.state.injuries
            and (
                e.state.injuries[k].est_return is None
                or e.state.injuries[k].est_return > e.state.today
            )
        ],
        top_players=[_pref(e, k) for k in sorted(t.players, key=lambda k: -e.sim.ppg(k))[:8]],
        ir=[_pref(e, k) for k in t.ir],
    )


# ---------------------------------------------------------------------------------------------
# matchup_preview


class MatchupIn(BaseModel):
    team: str | None = Field(None, description="Team name or id; defaults to my team")
    opponent: str | None = Field(
        None, description="Opponent team; defaults to the next scheduled one if matchups are loaded"
    )
    start: date | None = Field(None, description="First day of the matchup; defaults to today")


class DayLine(BaseModel):
    day: date
    team_points: float
    opponent_points: float


class MatchupOut(Stamped):
    team: str
    opponent: str
    team_expected: float
    opponent_expected: float
    win_probability: float
    by_day: list[DayLine]
    note: str


def matchup_preview(inp: MatchupIn) -> MatchupOut:
    e = engine()
    tid = e.team(inp.team)
    if inp.opponent:
        oid = e.team(inp.opponent)
    else:
        nxt = [
            (w, a, b)
            for w, a, b, sa, sb in e.state.matchups
            if (sa is None or sb is None) and tid in (a, b)
        ]
        if not nxt:
            raise ToolError("No schedule loaded: give an opponent.")
        _, a, b = nxt[0]
        oid = b if a == tid else a
    start = inp.start or e.state.today
    wk = T.week_sim(e.state, start)
    lines = []
    for d in sorted(set(wk.grid.dates)):
        rows = [i for i, x in enumerate(wk.grid.dates) if x == d]  # every replay of this day

        def day_pts(keys: list[str], rows: list[int] = rows, day: date = d) -> float:
            grid = DayGrid([day] * len(rows), wk.grid.plays[rows], wk.grid.team_index)
            return LineupSim(e.state, grid).run(keys).per_day

        lines.append(
            DayLine(
                day=d,
                team_points=round(day_pts(e.state.teams[tid].players), 1),
                opponent_points=round(day_pts(e.state.teams[oid].players), 1),
            )
        )
    a, b = wk.per_matchup(e.state.teams[tid].players), wk.per_matchup(e.state.teams[oid].players)
    return MatchupOut(
        **_stamp(e),
        team=e.state.teams[tid].name,
        opponent=e.state.teams[oid].name,
        team_expected=round(a, 1),
        opponent_expected=round(b, 1),
        win_probability=round(win_probability(a, b), 3),
        by_day=lines,
        note="NHL schedule not loaded yet: game days are simulated, "
        "so treat day-by-day numbers as rough.",
    )


# ---------------------------------------------------------------------------------------------
# rosters for the web app's pickers (not an agent tool)


def rosters() -> dict:
    """Every team's players, for the Trade page. Plain data, no new numbers."""
    e = engine()
    me = env().dynasty_my_team_id
    out = []
    for t in e.state.teams.values():
        players = [_pref(e, k).model_dump(mode="json") for k in t.players]
        ir = [_pref(e, k).model_dump(mode="json") for k in t.ir]
        players.sort(key=lambda p: (p["group"], -p["points_per_game"]))
        out.append({"team_id": t.team_id, "name": t.name, "players": players, "ir": ir})
    out.sort(key=lambda t: t["name"].lower())
    return {**_stamp(e), "my_team_id": e.team(me) if me else None, "teams": out}


# ---------------------------------------------------------------------------------------------
# compare_teams


class CompareIn(BaseModel):
    team_a: str | None = Field(None, description="defaults to my team")
    team_b: str


class CompareOut(Stamped):
    a: TeamReportOut
    b: TeamReportOut
    a_win_probability: float


def compare_teams(inp: CompareIn) -> CompareOut:
    e = engine()
    a = team_report(TeamIn(team=inp.team_a))
    b = team_report(TeamIn(team=inp.team_b))
    return CompareOut(
        **_stamp(e), a=a, b=b, a_win_probability=round(win_probability(a.now_score, b.now_score), 3)
    )


# ---------------------------------------------------------------------------------------------
# find_player / player_value


class FindPlayerIn(BaseModel):
    query: str = Field(description="Full or partial player name")


class FoundPlayer(PlayerRef):
    owner: str | None = Field(
        None, description="Fantasy team that owns him, or None for a free agent"
    )


class FindPlayerOut(Stamped):
    matches: list[FoundPlayer]


def find_player(inp: FindPlayerIn) -> FindPlayerOut:
    e = engine()
    q = normalise(inp.query)
    owner = e.state.owner
    hits = [k for k, p in e.state.players.items() if q and (q in normalise(p["name"]) or q in k)]
    hits.sort(key=lambda k: (normalise(e.name(k)) != q, -e.sim.ppg(k)))
    return FindPlayerOut(
        **_stamp(e),
        matches=[
            FoundPlayer(
                **_pref(e, k).model_dump(),
                owner=e.state.teams[owner[k]].name if k in owner else None,
            )
            for k in hits[:10]
        ],
    )


class PlayerValueIn(BaseModel):
    player: str = Field(description="Player name or player_key")


class PlayerValueOut(Stamped):
    player: FoundPlayer
    projection_source: str
    games_left: float
    value_above_replacement: float = Field(
        description="Rest-of-season fantasy points above a free-agent replacement"
    )
    group_rank: int


def player_value(inp: PlayerValueIn) -> PlayerValueOut:
    e = engine()
    k = e.player(inp.player)
    v = e.values[k]
    owner = e.state.owner
    src = (
        "CSG Fantasy Hockey Spreadsheet (preseason)"
        if v.projection_source == "csg"
        else "no projection available"
    )
    return PlayerValueOut(
        **_stamp(e),
        player=FoundPlayer(
            **_pref(e, k).model_dump(), owner=e.state.teams[owner[k]].name if k in owner else None
        ),
        projection_source=src,
        games_left=v.games_left,
        value_above_replacement=v.value_above_replacement,
        group_rank=v.group_rank,
    )


# ---------------------------------------------------------------------------------------------
# evaluate_trade


class TradeIn(BaseModel):
    team_a: str | None = Field(None, description="defaults to my team")
    a_gives: list[str] = Field(description="Players team_a sends (names or keys)")
    team_b: str
    b_gives: list[str] = Field(description="Players team_b sends (names or keys)")


class TradeSideOut(BaseModel):
    team: str
    gives: list[str]
    gets: list[str]
    now_before: float
    now_after: float
    change: float
    playoff_odds_before: float
    playoff_odds_after: float
    drops_required: list[str]
    notes: list[str]


class TradeOut(Stamped):
    a: TradeSideOut
    b: TradeSideOut
    accept_likelihood: str = Field(
        description="Guess at whether team_b says yes, from how the deal changes team_b"
    )
    trading_closed: bool
    note: str


def _side(e: Engine, s: T.TradeSide) -> TradeSideOut:
    n = e.name
    return TradeSideOut(
        team=s.team_name,
        gives=[n(k) for k in s.gives],
        gets=[n(k) for k in s.gets],
        now_before=s.now_before,
        now_after=s.now_after,
        change=s.delta,
        playoff_odds_before=s.playoff_odds_before,
        playoff_odds_after=s.playoff_odds_after,
        drops_required=[n(k) for k in s.drops_required],
        notes=s.notes,
    )


def evaluate_trade(inp: TradeIn) -> TradeOut:
    e = engine()
    a, b = e.team(inp.team_a), e.team(inp.team_b)
    try:
        r = T.evaluate_trade(
            e.state,
            e.sim,
            a,
            [e.player(p) for p in inp.a_gives],
            b,
            [e.player(p) for p in inp.b_gives],
        )
    except ValueError as err:
        raise ToolError(str(err)) from err
    note = r.note + (" Trading is closed: the deadline has passed." if r.closed else "")
    return TradeOut(
        **_stamp(e),
        a=_side(e, r.a),
        b=_side(e, r.b),
        accept_likelihood=r.accept_likelihood,
        trading_closed=r.closed,
        note=note,
    )


# ---------------------------------------------------------------------------------------------
# trade_targets


class TradeTargetsIn(BaseModel):
    team: str | None = Field(None, description="defaults to my team")
    need: Group | None = Field(None, description="F, D or G to fix; omit to search every position")
    limit: int = 5


class Proposal(BaseModel):
    partner: str
    you_give: list[str]
    you_get: list[str]
    your_change: float = Field(description="Change in your expected points per matchup")
    their_change: float
    accept_likelihood: str
    partner_weakest_groups: list[str]
    your_playoff_odds_before: float | None = None
    your_playoff_odds_after: float | None = None
    drops_required: list[str] = []


class TradeTargetsOut(Stamped):
    team: str
    need: str | None
    proposals: list[Proposal]
    trading_closed: bool
    note: str


def trade_targets(inp: TradeTargetsIn) -> TradeTargetsOut:
    e = engine()
    tid = e.team(inp.team)
    props = T.trade_targets(e.state, e.sim, tid, inp.need, e.weakest, limit=inp.limit)
    out = []
    for p in props:
        r = p.result
        out.append(
            Proposal(
                partner=p.partner_name,
                you_give=[e.name(k) for k in p.gives],
                you_get=[e.name(k) for k in p.gets],
                your_change=p.my_delta,
                their_change=p.their_delta,
                accept_likelihood=p.accept_likelihood,
                partner_weakest_groups=p.partner_needs,
                your_playoff_odds_before=r.a.playoff_odds_before if r else None,
                your_playoff_odds_after=r.a.playoff_odds_after if r else None,
                drops_required=[e.name(k) for k in r.a.drops_required] if r else [],
            )
        )
    return TradeTargetsOut(
        **_stamp(e),
        team=e.state.teams[tid].name,
        need=inp.need,
        proposals=out,
        trading_closed=T.trade_deadline_passed(e.state),
        note=T.SEASON_ONLY_NOTE
        + (
            ""
            if out
            else " No trade passes the fairness rules right now. That is the answer:"
            " tell the user so and do not retry with other teams."
        ),
    )


# ---------------------------------------------------------------------------------------------
# free_agents


class FreeAgentsIn(BaseModel):
    team: str | None = Field(None, description="defaults to my team")
    position: Group | None = None
    limit: int = 8
    acquisitions_used: int | None = Field(
        None, description="Pickups already made this matchup, if known"
    )


class FAMove(BaseModel):
    add: PlayerRef
    drop: str | None
    gain_this_matchup: float = Field(description="Change in expected points over the next 7 days")
    gain_per_matchup_rest_of_season: float


class FreeAgentsOut(Stamped):
    team: str
    moves: list[FAMove]
    acquisitions_remaining: str


def free_agents(inp: FreeAgentsIn) -> FreeAgentsOut:
    e = engine()
    tid = e.team(inp.team)
    moves = T.free_agents(e.state, e.sim, tid, inp.position, inp.limit)
    per = e.state.league.transactions.acquisitions_per_matchup
    rem = (
        f"{max(0, per - inp.acquisitions_used)} of {per}"
        if inp.acquisitions_used is not None
        else f"unknown of {per} (tell me how many pickups you've made this matchup)"
    )
    return FreeAgentsOut(
        **_stamp(e),
        team=e.state.teams[tid].name,
        acquisitions_remaining=rem,
        moves=[
            FAMove(
                add=_pref(e, m.add),
                drop=e.name(m.drop) if m.drop else None,
                gain_this_matchup=m.gain_this_matchup,
                gain_per_matchup_rest_of_season=m.gain_rest_of_season,
            )
            for m in moves
        ],
    )


# ---------------------------------------------------------------------------------------------
# drop_candidates


class DropIn(BaseModel):
    team: str | None = Field(None, description="defaults to my team")
    limit: int = 6


class DropLine(BaseModel):
    player: PlayerRef
    loss_per_matchup: float = Field(description="Expected points per matchup lost if he is dropped")
    start_share: float = Field(description="Share of his team's games he would be in the lineup")


class DropOut(Stamped):
    team: str
    candidates: list[DropLine]


def drop_candidates(inp: DropIn) -> DropOut:
    e = engine()
    tid = e.team(inp.team)
    return DropOut(
        **_stamp(e),
        team=e.state.teams[tid].name,
        candidates=[
            DropLine(
                player=_pref(e, d.player_key),
                loss_per_matchup=d.loss_per_matchup,
                start_share=d.start_share,
            )
            for d in T.drop_candidates(e.state, e.sim, tid, inp.limit)
        ],
    )


# ---------------------------------------------------------------------------------------------

TOOLS = {
    "data_status": (
        data_status,
        DataStatusIn,
        "Newest data dates, projections source, injury report date, warnings, "
        "days to the trade deadline.",
    ),
    "league_table": (
        league_table,
        LeagueTableIn,
        "All teams: record, expected points per matchup, rank, playoff odds, tier.",
    ),
    "team_report": (
        team_report,
        TeamIn,
        "One team: scores, ranks, strengths and weaknesses by F/D/G, injured players, top players.",
    ),
    "matchup_preview": (
        matchup_preview,
        MatchupIn,
        "Expected points for both sides over the next 7 days, by day, and win probability.",
    ),
    "compare_teams": (compare_teams, CompareIn, "Two teams side by side by position group."),
    "find_player": (
        find_player,
        FindPlayerIn,
        "Search players by name: player_key, owner, injury status, points per game.",
    ),
    "player_value": (
        player_value,
        PlayerValueIn,
        "A player's projection and source, value above replacement and positional rank.",
    ),
    "evaluate_trade": (
        evaluate_trade,
        TradeIn,
        "Before and after for both teams of a proposed trade: points, playoff odds, "
        "drops required, acceptance guess.",
    ),
    "trade_targets": (
        trade_targets,
        TradeTargetsIn,
        "Concrete trade offers that improve the team, optionally at one position "
        "(need = F, D or G).",
    ),
    "free_agents": (
        free_agents,
        FreeAgentsIn,
        "Best free-agent pickups with the player to drop, ranked by points added; "
        "acquisitions remaining.",
    ),
    "drop_candidates": (
        drop_candidates,
        DropIn,
        "Players on the roster whose loss would cost the fewest points: who to drop.",
    ),
}


def call(name: str, args: dict | None = None) -> BaseModel:
    if name not in TOOLS:
        raise ToolError(f"Unknown tool {name}")
    fn, model, _ = TOOLS[name]
    return fn(model.model_validate(args or {}))
