"""Command line entry point: `dynasty <command>`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from dynasty import __version__

API_HOST = "127.0.0.1"

app = typer.Typer(no_args_is_help=True, help="Fantasy hockey GM assistant.")
ingest_app = typer.Typer(no_args_is_help=True, help="Load data files into the database.")
refresh_app = typer.Typer(no_args_is_help=True, help="Fetch fresh data from the internet.")
players_app = typer.Typer(no_args_is_help=True, help="Player matching.")
app.add_typer(ingest_app, name="ingest")
app.add_typer(refresh_app, name="refresh")
app.add_typer(players_app, name="players")


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(__version__)


@app.command()
def serve(port: int = 8000, reload: bool = False) -> None:
    """Run the API that the web UI talks to. It has no login, so it listens on this PC only."""
    import uvicorn

    uvicorn.run("dynasty.api.app:app", host=API_HOST, port=port, reload=reload)


@app.command()
def migrate() -> None:
    """Create or upgrade the database schema."""
    from dynasty.db import connect

    connect()
    typer.echo("Database is up to date.")


def _report(result) -> None:  # noqa: ANN001
    if result.skipped:
        typer.echo(f"{result.source}: this exact file was already loaded; nothing changed.")
    else:
        typer.echo(f"{result.source}: loaded {result.rows} rows.")


def _run_ingest(fn, *args) -> None:  # noqa: ANN001
    from dynasty.db import connect
    from dynasty.ingest import IngestError, log

    con = connect()
    try:
        _report(fn(con, *args))
    except IngestError as e:
        log(con, getattr(fn, "__module__", "ingest").split(".")[-1], "", 0, "failed", str(e))
        typer.echo(f"Nothing loaded. {len(e.errors)} problem(s):", err=True)
        for err in e.errors[:30]:
            typer.echo(f"  - {err}", err=True)
        raise typer.Exit(1) from e


@ingest_app.command("projections")
def ingest_projections_cmd(file: Path) -> None:
    """Load a CSG projections CSV export."""
    from dynasty.ingest.projections_csv import ingest_projections

    _run_ingest(ingest_projections, file)


@ingest_app.command("injuries")
def ingest_injuries_cmd(file: Path) -> None:
    """Load a saved ESPN injury report CSV (fallback for `dynasty refresh injuries`)."""
    from dynasty.ingest.injuries import ingest_injuries_csv

    _run_ingest(ingest_injuries_csv, file)


@ingest_app.command("league")
def ingest_league_cmd(folder: Path) -> None:
    """Load your league from a folder: teams.csv, rosters.csv and optionally matchups.csv."""
    from dynasty.ingest.league_csv import ingest_league

    _run_ingest(ingest_league, folder)


@refresh_app.command("injuries")
def refresh_injuries_cmd() -> None:
    """Fetch the current ESPN NHL injury report."""
    from dynasty.ingest.injuries import refresh_injuries

    _run_ingest(refresh_injuries)


@players_app.command("review")
def players_review() -> None:
    """List every link made on surname + first-name variant, for checking."""
    from dynasty.db import connect

    rows = (
        connect()
        .execute(
            "SELECT source, name_in_source, player_key, rule FROM resolver_links ORDER BY logged_at"
        )
        .fetchall()
    )
    if not rows:
        typer.echo("No fuzzy links to review.")
    for src, name, key, rule in rows:
        typer.echo(f"{src}: {name!r} -> {key}  ({rule})")


@app.command()
def tool(name: str, args: str = typer.Argument("{}", help="JSON arguments")) -> None:
    """Run one GM tool and print its JSON: `dynasty tool trade_targets '{"need":"D"}'`."""
    from dynasty.tools import ToolError, call

    try:
        typer.echo(call(name, json.loads(args)).model_dump_json(indent=2))
    except ToolError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e


@app.command()
def ask(question: str, show_tools: bool = True) -> None:
    """Ask the GM agent a question (needs Ollama running)."""
    from dynasty.agent.loop import run

    for ev in run(question):
        if ev["type"] == "tool_call" and show_tools:
            typer.secho(f"  -> {ev['name']}({json.dumps(ev['arguments'])})", fg="cyan")
        elif ev["type"] in ("answer", "error"):
            typer.echo(ev["text"])


def _tool_or_exit(name: str, args: dict):  # noqa: ANN202
    from dynasty.tools import ToolError, call

    try:
        return call(name, args)
    except ToolError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e


@app.command()
def trades(
    need: str = typer.Option(None, help="F, D or G"), team: str = typer.Option(None)
) -> None:
    """Best trade offers for your team."""
    out = _tool_or_exit("trade_targets", {"need": need, "team": team})
    typer.echo(f"{out.team} - data as of {out.as_of}. {out.note}")
    if out.trading_closed:
        typer.echo("The trade deadline has passed.")
    for p in out.proposals:
        odds = ""
        if p.your_playoff_odds_after is not None:
            before, after = p.your_playoff_odds_before, p.your_playoff_odds_after
            odds = f", playoff odds {before:.0%} -> {after:.0%}"
        typer.echo(
            f"- {p.partner}: give {' + '.join(p.you_give)}, get {' + '.join(p.you_get)}: "
            f"you {p.your_change:+.1f}, them {p.their_change:+.1f} pts/matchup, "
            f"accept {p.accept_likelihood}{odds}"
        )
    if not out.proposals:
        typer.echo("No trade found that helps you.")


@app.command()
def pickups(
    position: str = typer.Option(None, help="F, D or G"), team: str = typer.Option(None)
) -> None:
    """Best free-agent pickups, each with the player to drop."""
    out = _tool_or_exit("free_agents", {"position": position, "team": team})
    typer.echo(f"{out.team} - acquisitions left: {out.acquisitions_remaining}")
    for m in out.moves:
        drop = f", drop {m.drop}" if m.drop else ""
        typer.echo(
            f"- add {m.add.name} ({m.add.group}, {m.add.nhl_team}){drop}: "
            f"{m.gain_per_matchup_rest_of_season:+.1f} pts/matchup, "
            f"this week {m.gain_this_matchup:+.1f}"
        )


@app.command()
def drops(team: str = typer.Option(None)) -> None:
    """Players whose loss would cost your team the fewest points."""
    out = _tool_or_exit("drop_candidates", {"team": team})
    for d in out.candidates:
        inj = f" [{d.player.injury}]" if d.player.injury else ""
        typer.echo(
            f"- {d.player.name} ({d.player.group}): costs {d.loss_per_matchup:.1f} pts/matchup{inj}"
        )


@app.command()
def trade(
    give: Annotated[list[str], typer.Option(help="Player you give (repeat for more)")],
    get: Annotated[list[str], typer.Option(help="Player you get (repeat for more)")],
    partner: str = typer.Option(..., "--with", help="The other team"),
    team: str = typer.Option(None),
) -> None:
    """Check a trade: `dynasty trade --give "A" --get "B" --with "Their team"`."""
    out = _tool_or_exit(
        "evaluate_trade", {"team_a": team, "a_gives": give, "team_b": partner, "b_gives": get}
    )
    for side in (out.a, out.b):
        drops_ = f"; must drop {', '.join(side.drops_required)}" if side.drops_required else ""
        typer.echo(
            f"{side.team}: {side.now_before:.1f} -> {side.now_after:.1f} pts/matchup "
            f"({side.change:+.1f}), "
            f"playoff odds {side.playoff_odds_before:.0%} -> {side.playoff_odds_after:.0%}{drops_}"
        )
    typer.echo(f"Chance {out.b.team} accepts: {out.accept_likelihood}. {out.note}")
