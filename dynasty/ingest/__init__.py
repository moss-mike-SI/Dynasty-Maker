"""Loaders that bring outside data into DuckDB. Each matches players through dynasty.identity."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime

import duckdb


@dataclass
class IngestResult:
    source: str
    rows: int = 0
    skipped: bool = False
    errors: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


class IngestError(ValueError):
    def __init__(self, source: str, errors: list[str]):
        super().__init__(
            f"{source}: {len(errors)} row error(s); nothing loaded. First: {errors[:5]}"
        )
        self.errors = errors


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def already_loaded(con: duckdb.DuckDBPyConnection, source: str, digest: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM ingest_log WHERE source = ? AND file_hash = ? AND outcome = 'ok'",
        [source, digest],
    ).fetchone()
    return bool(row[0])


def log(
    con: duckdb.DuckDBPyConnection,
    source: str,
    digest: str,
    rows: int,
    outcome: str,
    detail: str = "",
) -> None:
    con.execute(
        "INSERT INTO ingest_log VALUES (?, ?, ?, ?, ?, ?)",
        [source, digest, rows, outcome, detail[:2000], datetime.now()],
    )


def num(v: str | None) -> float | None:
    v = (v or "").strip()
    return float(v) if v else None
