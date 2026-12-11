"""DuckDB connection and schema migrations."""

from __future__ import annotations

from pathlib import Path

import duckdb

from dynasty.config import env

SCHEMA_VERSION = 1

MIGRATIONS: dict[int, list[str]] = {
    1: [
        """CREATE TABLE IF NOT EXISTS players (
            player_key VARCHAR PRIMARY KEY, name VARCHAR NOT NULL, pos_group VARCHAR NOT NULL,
            nhl_team VARCHAR, created_by VARCHAR)""",
        """CREATE TABLE IF NOT EXISTS player_source_ids (
            source VARCHAR, source_id VARCHAR, player_key VARCHAR,
            PRIMARY KEY (source, source_id))""",
        """CREATE TABLE IF NOT EXISTS resolver_links (
            source VARCHAR, name_in_source VARCHAR, player_key VARCHAR, rule VARCHAR,
            logged_at TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS injuries (
            report_date DATE, player_key VARCHAR, team VARCHAR, status VARCHAR,
            est_return_date DATE, note_date DATE, note VARCHAR, source VARCHAR)""",
        """CREATE TABLE IF NOT EXISTS external_projections (
            source VARCHAR, file_hash VARCHAR, file_date DATE, player_key VARCHAR,
            stat VARCHAR, total DOUBLE)""",
        """CREATE TABLE IF NOT EXISTS fantasy_teams (
            snapshot_date DATE, team_id VARCHAR, name VARCHAR,
            wins INTEGER, losses INTEGER, ties INTEGER)""",
        """CREATE TABLE IF NOT EXISTS roster_entries (
            snapshot_date DATE, team_id VARCHAR, player_key VARCHAR, slot VARCHAR)""",
        """CREATE TABLE IF NOT EXISTS matchups (
            week INTEGER, team_a VARCHAR, team_b VARCHAR, score_a DOUBLE, score_b DOUBLE)""",
        """CREATE TABLE IF NOT EXISTS ingest_log (
            source VARCHAR, file_hash VARCHAR, rows_loaded INTEGER, outcome VARCHAR,
            detail VARCHAR, loaded_at TIMESTAMP)""",
        "CREATE TABLE IF NOT EXISTS schema_version (version INTEGER)",
    ],
}


def connect(path: Path | str | None = None) -> duckdb.DuckDBPyConnection:
    """Open (and migrate) the database. Pass ':memory:' in tests."""
    target = str(path) if path is not None else str(env().data_dir / "dynasty.duckdb")
    try:
        con = duckdb.connect(target)
    except duckdb.IOException as e:
        msg = str(e).lower()
        if "lock" in msg or "used by another process" in msg:
            raise RuntimeError(
                f"The database {target} is in use by another program, usually an older "
                "Dynasty-Maker window that is still running. Close every Dynasty-Maker window "
                "(or press Ctrl+C in it), then start again."
            ) from e
        raise
    migrate(con)
    return con


def migrate(con: duckdb.DuckDBPyConnection) -> int:
    con.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER)")
    row = con.execute("SELECT max(version) FROM schema_version").fetchone()
    current = row[0] or 0
    for version in sorted(v for v in MIGRATIONS if v > current):
        for stmt in MIGRATIONS[version]:
            con.execute(stmt)
        con.execute("INSERT INTO schema_version VALUES (?)", [version])
    return max(current, SCHEMA_VERSION)
