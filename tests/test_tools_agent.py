import json

from fastapi.testclient import TestClient

from dynasty.agent import loop
from dynasty.api.app import create_app


def test_every_tool_runs_on_fixture_league(gm):
    assert gm.call("data_status").days_to_trade_deadline > 0
    table = gm.call("league_table")
    assert len(table.teams) == 12 and table.weights_version
    rep = gm.call("team_report", {})
    assert rep.team_id == "1" and len(rep.groups) == 3
    gm.call("matchup_preview", {"opponent": "Fixture Team 2"})
    gm.call("compare_teams", {"team_b": "2"})
    p = gm.call("find_player", {"query": rep.top_players[0].name}).matches[0]
    assert p.owner == "Fixture Team 1"
    assert gm.call("player_value", {"player": p.player_key}).group_rank >= 1
    other = gm.call("team_report", {"team": "2"}).top_players[0].name
    tr = gm.call("evaluate_trade", {"a_gives": [p.name], "team_b": "2", "b_gives": [other]})
    assert tr.a.gives == [p.name] and tr.b.gives == [other]
    assert "season only" in tr.note
    gm.call("trade_targets", {"need": "D", "limit": 2})
    fa = gm.call("free_agents", {"acquisitions_used": 1})
    assert fa.acquisitions_remaining == "1 of 2"
    assert gm.call("drop_candidates", {}).candidates


class FakeOllama:
    """Calls team_report, then answers with a number taken from the tool result."""

    def __init__(self):
        self.turn = 0

    def chat(self, model, messages, tools, options):
        self.turn += 1
        if self.turn == 1:
            return {
                "message": {
                    "content": "",
                    "tool_calls": [{"function": {"name": "team_report", "arguments": {}}}],
                }
            }
        result = json.loads(messages[-1]["content"])
        return {"message": {"content": f"You rank {result['now_rank']}."}}


def test_agent_loop_runs_tools_and_answers(gm):
    events = list(loop.run("How good is my team?", client=FakeOllama(), model="fake"))
    kinds = [e["type"] for e in events]
    assert kinds == ["tool_call", "tool_result", "answer"]
    assert events[-1]["text"].startswith("You rank ")


def test_api_tool_route(gm):
    c = TestClient(create_app())
    r = c.post("/api/tools/league_table", json={})
    assert r.status_code == 200 and len(r.json()["teams"]) == 12
    assert c.post("/api/tools/team_report", json={"team": "nope"}).status_code == 422


def test_rosters_route_and_my_team_words(gm):
    body = TestClient(create_app()).get("/api/rosters").json()
    assert body["my_team_id"] == "1" and len(body["teams"]) == 12
    assert all(t["players"] for t in body["teams"])
    assert gm.call("team_report", {"team": "my team"}).team_id == "1"
    empty = gm.call("trade_targets", {"need": "G", "limit": 1})
    assert empty.proposals or "do not retry" in empty.note
