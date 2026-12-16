"""FastAPI application: REST + WebSocket API, and the built dashboard (if present) as static files."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from qa_agent import __version__
from qa_agent.api.routers import apps, findings, misc, reports, runs, test_cases, ws
from qa_agent.config import get_settings
from qa_agent.db.session import db_session, ensure_local_user, init_db
from qa_agent.runner.manager import RunManager, mark_orphaned_runs


def create_app(serve_frontend: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        init_db()
        mark_orphaned_runs()
        from qa_agent.db.repo import sync_cases_from_folder

        with db_session() as s:
            owner = ensure_local_user(s)
            sync_cases_from_folder(s, owner, get_settings().test_cases_dir)
        app.state.manager = RunManager()
        yield
        await app.state.manager.shutdown()

    app = FastAPI(title="QA Agent", version=__version__, lifespan=lifespan)
    origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
    extra = [o.strip() for o in get_settings().cors_origins.split(",") if o.strip()]
    if "*" in extra:
        origins = ["*"]
    else:
        origins.extend(o for o in extra if o not in origins)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _api_token_guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        from qa_agent.api.deps import require_api_access

        if request.url.path.startswith("/api/"):
            try:
                require_api_access(request)
            except HTTPException as e:
                return JSONResponse({"detail": e.detail}, status_code=e.status_code)
        return await call_next(request)

    # reports before runs: POST /api/runs/{id}/reports must win over /api/runs/{id}/{action}
    for r in (
        apps.router,
        reports.router,
        runs.router,
        findings.router,
        test_cases.router,
        misc.router,
        ws.router,
    ):
        app.include_router(r)

    dist = get_settings().frontend_dist
    if serve_frontend and (dist / "index.html").exists():
        if (dist / "assets").exists():
            app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(404)
            candidate = (dist / full_path).resolve()
            if full_path and candidate.is_file() and candidate.is_relative_to(Path(dist).resolve()):
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")

    return app
