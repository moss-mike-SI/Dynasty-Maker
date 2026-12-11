"""FastAPI application: health, one route per tool, the agent chat stream, uploads and refreshes.

Listens on 127.0.0.1 only (see `dynasty serve`): there is no login.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from dynasty import __version__

UPLOAD = File(...)
WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"


class ChatIn(BaseModel):
    message: str
    history: list[dict] = []


def create_app() -> FastAPI:
    from dynasty import tools as T

    app = FastAPI(title="Dynasty-Maker", version=__version__)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/tools")
    def list_tools() -> list[dict[str, str]]:
        return [{"name": n, "description": d} for n, (_, _, d) in T.TOOLS.items()]

    def make_route(name: str, fn, model):  # noqa: ANN001
        def route(body):  # noqa: ANN001, ANN202 - annotations set below for FastAPI
            try:
                return fn(body).model_dump(mode="json")
            except T.ToolError as e:
                raise HTTPException(422, str(e)) from e

        route.__annotations__ = {"body": model, "return": dict}
        route.__name__ = f"tool_{name}"
        app.post(f"/api/tools/{name}")(route)

    for name, (fn, model, _) in T.TOOLS.items():
        make_route(name, fn, model)

    @app.get("/api/rosters")
    def rosters() -> dict:
        try:
            return T.rosters()
        except T.ToolError as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/chat")
    def chat(body: ChatIn) -> StreamingResponse:
        from dynasty.agent.loop import run

        def events():
            try:
                for ev in run(body.message, body.history):
                    yield f"data: {json.dumps(ev)}\n\n"
            except Exception as e:  # noqa: BLE001 - surfaced in the UI
                yield f"data: {json.dumps({'type': 'error', 'text': str(e)})}\n\n"
            yield 'data: {"type": "done"}\n\n'

        return StreamingResponse(events(), media_type="text/event-stream")

    @app.post("/api/upload/{kind}")
    async def upload(kind: str, file: UploadFile = UPLOAD) -> dict:
        from dynasty.db import connect
        from dynasty.ingest import IngestError
        from dynasty.ingest.injuries import ingest_injuries_csv
        from dynasty.ingest.projections_csv import ingest_projections

        fns = {"projections": ingest_projections, "injuries": ingest_injuries_csv}
        if kind not in fns:
            raise HTTPException(
                400, "kind must be projections or injuries (use the CLI for a league folder)"
            )
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / (file.filename or f"{kind}.csv")
            p.write_bytes(await file.read())
            try:
                r = fns[kind](connect(), p)
            except IngestError as e:
                raise HTTPException(
                    422, {"message": "Nothing loaded", "errors": e.errors[:30]}
                ) from e
        return {"source": r.source, "rows": r.rows, "skipped": r.skipped}

    @app.post("/api/refresh/{source}")
    def refresh(source: str) -> dict:
        from dynasty.db import connect
        from dynasty.ingest.injuries import refresh_injuries

        if source != "injuries":
            raise HTTPException(
                400,
                "Only 'injuries' can be refreshed so far (ESPN and NHL feeds are not built yet)",
            )
        try:
            r = refresh_injuries(connect())
        except Exception as e:  # noqa: BLE001 - network problems are shown to the user
            raise HTTPException(502, f"Could not load the ESPN injury feed: {e}") from e
        return {"source": r.source, "rows": r.rows, "skipped": r.skipped}

    if WEB_DIST.exists():
        app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
    return app


app = create_app()
