"""Pydantic models for config/league.yaml, config/settings.yaml and .env."""

from __future__ import annotations

import csv
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO_ROOT / "config"


class RosterRules(BaseModel):
    slots: dict[str, int]
    max_goalies: int

    @property
    def active_size(self) -> int:
        """Players allowed outside IR (starters plus bench)."""
        return sum(n for slot, n in self.slots.items() if slot != "IR")


class Scoring(BaseModel):
    skater: dict[str, float]
    goalie: dict[str, float]


class Transactions(BaseModel):
    acquisitions_per_matchup: int
    waiver_days: int
    trade_deadline: datetime


class Schedule(BaseModel):
    matchup_length_weeks: int
    regular_season_matchups: int
    playoff_teams: int
    playoff_rounds: int
    ties_stand: bool
    seeding_tiebreaker: str


class LeagueConfig(BaseModel):
    platform: str
    espn_season: int
    teams: int
    format: str
    matchup: str
    lineup: str
    roster: RosterRules
    scoring: Scoring
    transactions: Transactions
    schedule: Schedule


class AgentSettings(BaseModel):
    model: str | None = None
    max_rounds: int = 8
    temperature: float = 0.1


class ProjectionSettings(BaseModel):
    baseline: str = "csg"
    # Used until the NHL schedule is loaded: chance that an NHL team plays on a given day.
    # 82 games over a 26-week regular season is about 3.2 games a week.
    team_game_probability: float = 0.46
    season_end: str = "2027-04-15"
    simulated_days: int = 3000  # precise simulation: reported numbers, verification
    screen_days: int = 160  # fast simulation: screening thousands of candidate trades
    seed: int = 7


class Tiers(BaseModel):
    contender_min_playoff_odds: float = 0.6
    rebuild_max_playoff_odds: float = 0.2


class Settings(BaseModel):
    agent: AgentSettings = Field(default_factory=AgentSettings)
    projection: ProjectionSettings = Field(default_factory=ProjectionSettings)
    stale_after_days: dict[str, int] = Field(default_factory=dict)
    refit: dict[str, float] = Field(default_factory=dict)
    tiers: Tiers = Field(default_factory=Tiers)
    api: dict[str, int] = Field(default_factory=dict)
    trades: dict[str, float] = Field(
        default_factory=lambda: {
            "fairness_tolerance": 2.0,
            "max_partner_loss": 3.0,
            "min_value_ratio": 0.9,
            "min_gain": 0.5,
        }
    )


class Env(BaseSettings):
    """Secrets and machine-specific values from .env (never committed)."""

    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    espn_league_id: str = ""
    espn_s2: str = ""
    espn_swid: str = ""
    dynasty_my_team_id: str = ""
    dynasty_data_dir: str = ""
    ollama_host: str = ""

    @property
    def data_dir(self) -> Path:
        d = (
            Path(self.dynasty_data_dir).expanduser()
            if self.dynasty_data_dir
            else Path.home() / ".dynasty"
        )
        d.mkdir(parents=True, exist_ok=True)
        return d


def _yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


@lru_cache
def league_config(path: Path = CONFIG_DIR / "league.yaml") -> LeagueConfig:
    return LeagueConfig.model_validate(_yaml(path))


@lru_cache
def settings(path: Path = CONFIG_DIR / "settings.yaml") -> Settings:
    return Settings.model_validate(_yaml(path))


def env() -> Env:
    return Env()


@lru_cache
def nhl_teams(path: Path = CONFIG_DIR / "teams.csv") -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def team_code(value: str) -> str:
    """Full name, ESPN code or NHL code -> NHL code. Unknown values (e.g. FA) pass through."""
    v = (value or "").strip()
    for t in nhl_teams():
        if v.lower() in (t["full_name"].lower(), t["espn_code"].lower(), t["nhl_code"].lower()):
            return t["nhl_code"]
    return v.upper()
