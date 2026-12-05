"""Production entry point: the API under /api and the built web app at /.

`make api` keeps serving the bare API at / for development. On the home server, uvicorn runs
`overload_api.serve:app`, and Tailscale puts HTTPS in front of it. The API's own paths (/program,
/profile) clash with the web app's pages, hence the /api prefix.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, MutableMapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles

from overload_api.db import API_ROOT, SessionLocal
from overload_api.main import app as api_app
from overload_api.services.catalog import seed_exercises

WEB_DIR = Path(os.environ.get("OVERLOAD_WEB_DIR", API_ROOT.parent / "app" / "dist"))

Scope = MutableMapping[str, Any]


class SinglePageApp(StaticFiles):
    """Static files, falling back to index.html so client-side routes survive a reload."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except HTTPException as err:
            if err.status_code != 404:
                raise
            response = None
        if response is None or response.status_code == 404:
            response = await super().get_response("index.html", scope)
        if response.media_type == "text/html":
            # Always revalidate the shell so a deploy shows up; hashed bundles can cache.
            response.headers["Cache-Control"] = "no-cache"
        return response


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # A mounted app's own lifespan doesn't run, so seed here.
    with SessionLocal() as db:
        seed_exercises(db)
    yield


def create_app(web_dir: Path = WEB_DIR) -> FastAPI:
    app = FastAPI(
        title="Overload", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "web": "yes" if web_dir.is_dir() else "no"}

    app.mount("/api", api_app)
    if web_dir.is_dir():
        app.mount("/", SinglePageApp(directory=web_dir, html=True), name="web")
    return app


app = create_app()
