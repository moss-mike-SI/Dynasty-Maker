from datetime import date
from pathlib import Path

import pytest

from dynasty import tools
from dynasty.db import connect
from dynasty.ingest.injuries import ingest_injuries_csv
from dynasty.ingest.league_csv import ingest_league
from dynasty.ingest.projections_csv import ingest_projections

FIX = Path(__file__).parent / "fixtures"
TODAY = date(2026, 12, 1)


@pytest.fixture
def con():
    return connect(":memory:")


@pytest.fixture
def loaded(con):
    ingest_projections(con, FIX / "projections_synthetic.csv", date(2026, 9, 25))
    ingest_injuries_csv(con, FIX / "injuries_synthetic.csv")
    ingest_league(con, FIX / "league", TODAY)
    return con


@pytest.fixture
def gm(loaded, monkeypatch):
    """Tools pointed at the fixture league, with team 1 as 'my team'."""
    monkeypatch.setenv("DYNASTY_MY_TEAM_ID", "1")
    tools.set_connection(loaded, TODAY)
    yield tools
    tools.set_connection(None)
