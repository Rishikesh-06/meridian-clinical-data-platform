"""FastAPI application entry point for the Mini Clinical Data Platform."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.queries import ClinicalQueryService
from src.api.schemas import AggregateQueryRequest, AggregateQueryResponse
from src.config import DEFAULT_OUTPUT_DIR
from src.logging_setup import get_logger

DEFAULT_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
]


def _get_allowed_origins() -> list[str]:
    env_origins = os.environ.get("CORS_ALLOWED_ORIGINS", "").strip()
    if not env_origins:
        return DEFAULT_ALLOWED_ORIGINS
    extra = [o.strip().rstrip("/") for o in env_origins.split(",") if o.strip()]
    return list(dict.fromkeys([*DEFAULT_ALLOWED_ORIGINS, *extra]))


def create_app(output_dir: Path = DEFAULT_OUTPUT_DIR) -> FastAPI:
    app = FastAPI(
        title="Meridian Clinical Research Platform API",
        version="1.0.0",
        description="Read-only, disclosure-protected aggregate query API for de-identified clinical research data.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_get_allowed_origins(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-Session-ID"],
    )

    service = ClinicalQueryService(output_dir=output_dir)
    # Vercel serverless filesystems are read-only outside /tmp; fall back safely.
    if os.environ.get("VERCEL"):
        log_file: Path | None = Path("/tmp/api_audit.jsonl")
    else:
        log_file = Path(output_dir) / "logs" / "api_audit.jsonl"
    try:
        logger = get_logger("cdp.api", log_file=log_file)
    except OSError:
        logger = get_logger("cdp.api", log_file=None)
    app.state.query_service = service

    @app.exception_handler(Exception)
    async def _safe_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        logger.error("api_unhandled_error", extra={"error_type": type(_exc).__name__})
        return JSONResponse(
            status_code=500,
            content={"error": "An internal error occurred. No clinical details were disclosed."},
        )

    @app.get("/api/v1/health")
    def health() -> dict[str, Any]:
        return service.health()

    @app.get("/api/v1/overview")
    def overview() -> dict[str, Any]:
        try:
            return service.get_overview()
        except FileNotFoundError:
            raise HTTPException(status_code=503, detail="Research database unavailable.")

    @app.get("/api/v1/research-question")
    def research_question() -> dict[str, Any]:
        try:
            return service.get_rq01()
        except FileNotFoundError:
            raise HTTPException(status_code=503, detail="Research database unavailable.")

    @app.get("/api/v1/data-quality")
    def data_quality() -> dict[str, Any]:
        try:
            return service.get_data_quality()
        except FileNotFoundError:
            raise HTTPException(status_code=503, detail="Research database unavailable.")

    @app.get("/api/v1/privacy-report")
    def privacy_report() -> dict[str, Any]:
        return service.get_privacy_report()

    @app.get("/api/v1/methodology")
    def methodology() -> dict[str, Any]:
        return service.get_methodology()

    @app.get("/api/v1/catalog/options")
    def catalog_options() -> dict[str, Any]:
        try:
            return service.get_catalog_options()
        except FileNotFoundError:
            raise HTTPException(status_code=503, detail="Research database unavailable.")

    @app.post("/api/v1/query/aggregate", response_model=AggregateQueryResponse)
    def query_aggregate(
        req: AggregateQueryRequest,
        x_session_id: str | None = Header(default="default", alias="X-Session-ID"),
    ) -> AggregateQueryResponse:
        session_id = re.sub(r"[^A-Za-z0-9_-]", "", (x_session_id or "default"))[:64] or "default"
        try:
            res = service.run_aggregate_query(req, session_id=session_id)
        except FileNotFoundError:
            raise HTTPException(status_code=503, detail="Research database unavailable.")
        logger.info(
            "aggregate_query",
            extra={
                "suppressed": res.suppressed,
                "reason": res.reason,
                "group_by": res.group_by,
                "has_dx": req.diagnosis_code is not None,
                "has_drug": req.drug_generic_name is not None,
                "has_lab": req.lab_code is not None,
            },
        )
        return res

    return app


app = create_app()
