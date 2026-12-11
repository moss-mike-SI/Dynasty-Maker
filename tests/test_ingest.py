from datetime import date

import pytest

from dynasty.ingest import IngestError
from dynasty.ingest.injuries import parse_feed
from dynasty.ingest.league_csv import ingest_league
from dynasty.ingest.projections_csv import ingest_projections
from tests.conftest import FIX


def test_projections_recompute_and_reingest_noop(con):
    r = ingest_projections(con, FIX / "projections_synthetic.csv", date(2026, 9, 25))
    assert r.rows == 430
    n = con.execute("SELECT count(*) FROM external_projections").fetchone()[0]
    assert ingest_projections(con, FIX / "projections_synthetic.csv").skipped
    assert con.execute("SELECT count(*) FROM external_projections").fetchone()[0] == n


def test_bad_file_loads_nothing(con, tmp_path):
    bad = tmp_path / "bad.csv"
    text = (FIX / "projections_synthetic.csv").read_text().splitlines()
    cols = text[0].split(",")
    row = text[1].split(",")
    row[cols.index("League_Proj_FPts")] = "999"
    bad.write_text("\n".join([text[0], text[2], ",".join(row)]))
    with pytest.raises(IngestError) as e:
        ingest_projections(con, bad)
    assert "line 3" in e.value.errors[0]
    assert con.execute("SELECT count(*) FROM players").fetchone()[0] == 0


def test_league_rejects_unknown_team_and_duplicates(con, tmp_path):
    ingest_projections(con, FIX / "projections_synthetic.csv")
    (tmp_path / "teams.csv").write_text("team_id,name\n1,A\n2,B\n")
    (tmp_path / "rosters.csv").write_text(
        "team_id,player,pos\n1,Orrin Crestfall,C\n2,Orrin Crestfall,C\n3,Marek Frostvik,C\n"
    )
    with pytest.raises(IngestError) as e:
        ingest_league(con, tmp_path)
    assert len(e.value.errors) == 2
    assert con.execute("SELECT count(*) FROM roster_entries").fetchone()[0] == 0


def test_parse_injury_feed_shape():
    payload = {
        "injuries": [
            {
                "displayName": "Edmonton Oilers",
                "injuries": [
                    {
                        "athlete": {
                            "displayName": "Invented Skater",
                            "position": {"abbreviation": "C"},
                        },
                        "status": "Day-To-Day",
                        "date": "2026-11-30T12:00Z",
                        "shortComment": "x",
                        "details": {"returnDate": "2026-12-05"},
                    }
                ],
            }
        ]
    }
    rows = parse_feed(payload, date(2026, 12, 1))
    assert rows[0]["player"] == "Invented Skater" and rows[0]["return"] == date(2026, 12, 5)
