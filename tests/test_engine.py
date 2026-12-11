from dynasty import trades as T
from dynasty.league import league_table, playoff_odds
from dynasty.league_state import load_state
from dynasty.lineup import LineupSim
from tests.conftest import TODAY


def _setup(con):
    st = load_state(con, TODAY)
    return st, LineupSim(st)


def test_adding_a_better_player_never_lowers_score(loaded):
    st, sim = _setup(loaded)
    me = st.teams["1"].players
    fa = max((k for k in st.players if k not in st.owner), key=sim.ppg)
    assert sim.per_matchup(me + [fa]) >= sim.per_matchup(me)


def test_same_seed_same_odds(loaded):
    st, sim = _setup(loaded)
    means = {t: sim.per_matchup(st.teams[t].players) for t in st.teams}
    assert playoff_odds(st, means) == playoff_odds(st, means)
    odds = [r.playoff_odds for r in league_table(st, sim)]
    assert abs(sum(odds) - st.league.schedule.playoff_teams) < 0.01  # odds are rounded


def test_trade_and_reverse_are_opposite(loaded):
    st, sim = _setup(loaded)
    a, b = st.teams["1"].players[0], st.teams["2"].players[0]
    fwd = T.evaluate_trade(st, sim, "1", [a], "2", [b], with_odds=False)
    st.teams["1"].players = [k for k in st.teams["1"].players if k != a] + [b]
    st.teams["2"].players = [k for k in st.teams["2"].players if k != b] + [a]
    back = T.evaluate_trade(st, sim, "1", [b], "2", [a], with_odds=False)
    assert abs(fwd.a.delta + back.a.delta) < 0.11 and abs(fwd.b.delta + back.b.delta) < 0.11


def test_fifth_goalie_is_flagged(loaded):
    st, sim = _setup(loaded)
    g2 = [k for k in st.teams["2"].players if st.players[k]["group"] == "G"][:2]
    f1 = [k for k in st.teams["1"].players if st.players[k]["group"] == "F"][:1]
    res = T.evaluate_trade(
        st, sim, "1", f1, "2", g2, with_odds=False
    )  # team 1 would hold 5 goalies
    dropped = [st.players[k]["group"] for k in res.a.drops_required]
    assert "G" in dropped


def test_moves_are_found(loaded):
    st, sim = _setup(loaded)
    tab = league_table(st, sim)
    props = T.trade_targets(st, sim, "1", None, {r.team_id: r.weakest_groups for r in tab}, limit=3)
    assert all(p.my_delta > 0 for p in props)
    fa = T.free_agents(st, sim, "1", limit=3)
    assert fa and all(m.add not in st.owner for m in fa)
    drops = T.drop_candidates(st, sim, "1")
    assert drops == sorted(drops, key=lambda d: d.loss_per_matchup)


def test_injured_player_out_until_return(loaded):
    st, sim = _setup(loaded)
    key, inj = next(iter(st.injuries.items()))
    avail = sim.available(key)
    for d, ok in zip(sim.grid.dates, avail, strict=True):
        if d < inj.est_return:
            assert not ok


def test_grid_replays_season_to_reach_target_days(loaded):
    from dynasty.lineup import make_grid

    st, _ = _setup(loaded)
    grid = make_grid(st, days=3000)
    assert len(grid.dates) >= 3000
    assert len(set(grid.dates)) < len(grid.dates)  # the remaining season is replayed


def test_suggested_trades_clear_min_gain_on_precise_sim(loaded):
    st, sim = _setup(loaded)
    tab = league_table(st, sim)
    weak = {r.team_id: r.weakest_groups for r in tab}
    min_gain = st.settings.trades["min_gain"]
    for team in ("3", "4", "7"):
        for p in T.trade_targets(st, sim, team, None, weak, limit=2):
            assert p.my_delta >= min_gain
