"""FastAPI application factory and REST endpoints for FileSure Company Search."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware

from backend.app.config import (
    DEFAULT_ARTIFACTS_DIR,
    MAX_RAW_QUERY_LENGTH,
    VALID_STATUSES,
)
from backend.app.middleware import (
    SecurityHeadersMiddleware,
    SlidingWindowRateLimiterMiddleware,
    StructuredLoggingMiddleware,
)
from backend.app.repository import SQLiteSearchRepository
from backend.app.schemas import (
    FiltersResponse,
    HealthResponse,
    ReadyResponse,
    SearchResponse,
)
from backend.app.service import CompanySearchService


def create_app(
    artifacts_dir: Path | None = None,
    rate_limit_per_min: int | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application with a read-only versioned DB."""
    resolved_artifacts = artifacts_dir or Path(
        os.getenv("FILESURE_ARTIFACTS_DIR", str(DEFAULT_ARTIFACTS_DIR))
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        repo = SQLiteSearchRepository.from_artifacts_dir(resolved_artifacts)
        app.state.repository = repo
        app.state.search_service = CompanySearchService(repo)
        # Cache available states from active read-only artifact for /filters
        conn = repo._get_connection()
        state_rows = conn.execute(
            "SELECT DISTINCT state_normalized FROM companies ORDER BY state_normalized ASC"
        ).fetchall()
        app.state.available_states = [str(row[0]) for row in state_rows]
        try:
            yield
        finally:
            repo.close()

    app = FastAPI(
        title="FileSure Company Search API",
        version="1.0.0",
        description=(
            "Production backend for searching Indian companies by current name, "
            "former name, misspelled name, or 21-character CIN."
        ),
        lifespan=lifespan,
    )

    cors_origins_env = os.getenv("FILESURE_CORS_ORIGINS", "*")
    allowed_origins = [o.strip() for o in cors_origins_env.split(",") if o.strip()]
    resolved_rate_limit = (
        rate_limit_per_min
        if rate_limit_per_min is not None
        else int(os.getenv("FILESURE_RATE_LIMIT_PER_MIN", "120"))
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["*"],
    )
    app.add_middleware(
        SlidingWindowRateLimiterMiddleware,
        max_requests=resolved_rate_limit,
        window_seconds=60,
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(StructuredLoggingMiddleware)

    @app.get("/health", response_model=HealthResponse, tags=["Ops"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/ready", response_model=ReadyResponse, tags=["Ops"])
    def ready(request: Request) -> ReadyResponse:
        repo: SQLiteSearchRepository = request.app.state.repository
        info = repo.health_check()
        return ReadyResponse(**info)  # type: ignore[arg-type]

    @app.get("/api/v1/companies/filters", response_model=FiltersResponse, tags=["Search"])
    def get_filters(request: Request) -> FiltersResponse:
        return FiltersResponse(
            statuses=list(VALID_STATUSES),
            states=list(request.app.state.available_states),
        )

    @app.get("/api/v1/companies/search", response_model=SearchResponse, tags=["Search"])
    def search_companies(
        request: Request,
        q: Annotated[
            str | None,
            Query(
                max_length=MAX_RAW_QUERY_LENGTH,
                description="Company name (current, former, or misspelled) or 21-character CIN.",
            ),
        ] = None,
        status: Annotated[
            list[str] | None,
            Query(description="Optional status filter (repeatable or comma-separated)."),
        ] = None,
        state: Annotated[
            list[str] | None,
            Query(description="Optional state filter (full name or 2-letter RoC code)."),
        ] = None,
        limit: Annotated[
            int,
            Query(ge=1, le=50, description="Maximum number of primary results to return."),
        ] = 20,
        debug: Annotated[
            bool,
            Query(description="Include per-signal score breakdown for ranking verification."),
        ] = False,
    ) -> SearchResponse:
        service: CompanySearchService = request.app.state.search_service
        try:
            return service.search(
                q=q,
                statuses=status,
                states=state,
                limit=limit,
                include_breakdown=debug,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return app


app = create_app()
