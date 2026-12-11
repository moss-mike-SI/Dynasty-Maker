"""Player keys and resolve_player(), the one matcher every ingest module uses.

Matching order (README, "Player identity"):
  1. a source id seen before, 2. config/player_aliases.csv, 3. same normalised name and group,
  4. same surname and group with variant first names, if exactly one player qualifies,
  5. otherwise a new player.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from datetime import datetime
from pathlib import Path

import duckdb

from dynasty.config import CONFIG_DIR, team_code

SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}
NICKNAMES = [
    {"alexander", "alex", "sasha", "alexandre", "aleksander"},
    {"mitchell", "mitch"},
    {"matthew", "matt"},
    {"michael", "mike", "mikey"},
    {"nicholas", "nick", "nicolas", "nico"},
    {"william", "will", "bill", "billy"},
    {"christopher", "chris"},
    {"joseph", "joe", "joey"},
    {"jacob", "jake"},
    {"anthony", "tony"},
    {"robert", "rob", "bob", "bobby"},
    {"daniel", "dan", "danny"},
    {"thomas", "tom", "tommy"},
    {"zachary", "zach", "zack"},
    {"samuel", "sam"},
    {"joshua", "josh"},
    {"benjamin", "ben"},
    {"jonathan", "jon", "johnny"},
    {"maxim", "max", "maxime"},
    {"evgeni", "evgeny", "yevgeni"},
    {"timothy", "tim"},
    {"cameron", "cam"},
    {"patrick", "pat"},
    {"frederick", "freddie", "fred"},
    {"jacob", "jakob"},
    {"alexis", "alex"},
    {"kristopher", "kris"},
    {"phillip", "phil"},
]


class AmbiguousPlayer(ValueError):
    """Two players share a name and position group; an alias entry must settle it."""


def pos_group(position: str) -> str:
    """C, LW, RW, W, F -> F; D -> D; G -> G. Multi-position strings use the first."""
    p = (position or "").upper().replace(" ", "").split("/")[0].split(",")[0]
    if p in ("G",):
        return "G"
    if p in ("D", "LD", "RD"):
        return "D"
    return "F"


def normalise(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[.'’`]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    parts = [p for p in s.split() if p not in SUFFIXES]
    return " ".join(parts)


def make_key(name: str, group: str) -> str:
    return f"{normalise(name).replace(' ', '-')}-{group.lower()}"


def first_names_match(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a.startswith(b) or b.startswith(a):
        return True
    return any(a in grp and b in grp for grp in NICKNAMES)


class Resolver:
    """Resolves source rows to player_key. Writes new players and source-id links to the db."""

    def __init__(
        self, con: duckdb.DuckDBPyConnection, aliases_path: Path = CONFIG_DIR / "player_aliases.csv"
    ):
        self.con = con
        self.aliases: dict[tuple[str, str], str] = {}
        if aliases_path.exists():
            with aliases_path.open(encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    self.aliases[
                        (row["source"].strip().lower(), normalise(row["name_in_source"]))
                    ] = row["player_key"].strip()
        self._load()

    def _load(self) -> None:
        rows = self.con.execute("SELECT player_key, name, pos_group FROM players").fetchall()
        self.players = {k: (n, g) for k, n, g in rows}
        self.by_norm: dict[tuple[str, str], list[str]] = {}
        self.by_surname: dict[tuple[str, str], list[str]] = {}
        for key, (name, group) in self.players.items():
            self._index(key, name, group)
        self.source_ids = {
            (s, i): k
            for s, i, k in self.con.execute(
                "SELECT source, source_id, player_key FROM player_source_ids"
            ).fetchall()
        }

    def _index(self, key: str, name: str, group: str) -> None:
        n = normalise(name)
        self.by_norm.setdefault((n, group), []).append(key)
        parts = n.split()
        if parts:
            self.by_surname.setdefault((parts[-1], group), []).append(key)

    def _link(self, source: str, name: str, key: str, rule: str) -> None:
        self.con.execute(
            "INSERT INTO resolver_links VALUES (?, ?, ?, ?, ?)",
            [source, name, key, rule, datetime.now()],
        )

    def resolve(
        self,
        name: str,
        team: str | None,
        position: str,
        source: str,
        source_id: str | None = None,
        update_team: bool = True,
    ) -> str:
        group = pos_group(position)
        source = source.lower()
        team = team_code(team) if team else None
        key = None
        if source_id and (source, str(source_id)) in self.source_ids:
            key = self.source_ids[(source, str(source_id))]
        if key is None:
            key = self.aliases.get((source, normalise(name))) or self.aliases.get(
                ("*", normalise(name))
            )
        if key is None:
            matches = self.by_norm.get((normalise(name), group), [])
            if len(matches) > 1:
                raise AmbiguousPlayer(
                    f"{name} ({group}) matches {matches}; add an alias in config/player_aliases.csv"
                )
            key = matches[0] if matches else None
        if key is None:
            parts = normalise(name).split()
            if len(parts) >= 2:
                cands = [
                    k
                    for k in self.by_surname.get((parts[-1], group), [])
                    if first_names_match(parts[0], normalise(self.players[k][0]).split()[0])
                ]
                if len(cands) == 1:
                    key = cands[0]
                    self._link(source, name, key, "surname+first-name variant")
        if key is None:
            key = make_key(name, group)
            if (
                key in self.players
            ):  # same key, different group impossible; same group handled above
                raise AmbiguousPlayer(f"{name}: key {key} already exists")
            self.con.execute(
                "INSERT INTO players VALUES (?, ?, ?, ?, ?)", [key, name, group, team, source]
            )
            self.players[key] = (name, group)
            self._index(key, name, group)
        elif update_team and team and team not in ("FA", ""):
            self.con.execute("UPDATE players SET nhl_team = ? WHERE player_key = ?", [team, key])
        if source_id and (source, str(source_id)) not in self.source_ids:
            self.con.execute(
                "INSERT INTO player_source_ids VALUES (?, ?, ?)", [source, str(source_id), key]
            )
            self.source_ids[(source, str(source_id))] = key
        return key


def resolve_player(
    con: duckdb.DuckDBPyConnection,
    name: str,
    team: str | None,
    position: str,
    source: str,
    source_id: str | None = None,
) -> str:
    return Resolver(con).resolve(name, team, position, source, source_id)
