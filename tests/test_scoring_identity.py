import pytest

from dynasty.identity import AmbiguousPlayer, Resolver, make_key, normalise
from dynasty.scoring import goalie_points, skater_points


def test_worked_scoring_examples():
    assert goalie_points({"W": 1, "SV": 30, "GA": 2}) == pytest.approx(6.0)
    assert skater_points({"G": 1, "PPP": 1, "SOG": 1}) == pytest.approx(3.7)


def test_keys_normalise_names():
    assert make_key("A.J. Greer", "F") == "aj-greer-f"
    assert normalise("Tim Stützle") == "tim stutzle"
    assert make_key("Patrick Maroon Jr.", "F") == "patrick-maroon-f"


def test_nickname_and_group_rules(con):
    r = Resolver(con)
    a = r.resolve("Samuel Montembeault", "MTL", "G", "nhl")
    assert r.resolve("Sam Montembeault", "Montreal Canadiens", "G", "espn") == a
    f = r.resolve("Elias Pettersson", "VAN", "C", "nhl")
    d = r.resolve("Elias Pettersson", "VAN", "D", "nhl")
    assert f != d and f.endswith("-f") and d.endswith("-d")


def test_team_or_position_change_keeps_key(con):
    r = Resolver(con)
    k = r.resolve("Test Player", "TOR", "C", "nhl")
    assert r.resolve("Test Player", "BOS", "LW", "espn") == k
    assert (
        con.execute("SELECT nhl_team FROM players WHERE player_key = ?", [k]).fetchone()[0] == "BOS"
    )


def test_source_ids_are_remembered(con):
    r = Resolver(con)
    k = r.resolve("Some Guy", "TOR", "C", "espn", source_id="123")
    assert (
        Resolver(con).resolve("Totally Different Spelling", None, "C", "espn", source_id="123") == k
    )


def test_same_name_same_group_is_ambiguous(con):
    con.execute("INSERT INTO players VALUES ('x-1-f', 'Twin Name', 'F', 'TOR', 't')")
    con.execute("INSERT INTO players VALUES ('x-2-f', 'Twin Name', 'F', 'BOS', 't')")
    with pytest.raises(AmbiguousPlayer):
        Resolver(con).resolve("Twin Name", None, "C", "espn")
