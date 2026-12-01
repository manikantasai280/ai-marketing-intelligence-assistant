"""FastAPI application entry point.  Run:  uvicorn app.main:app --reload  (from ./backend)"""
from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.core.errors import AuditError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("app")


def _error(status: int, code: str, message: str) -> JSONResponse:
    # One consistent error shape for every failure: {"error": {"code": ..., "message": ...}}
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def create_app() -> FastAPI:
    app = FastAPI(title="AI Marketing Intelligence Assistant", version="1.0.0",
                  description="Crawls a website, computes five deterministic SEO metrics and an overall score, "
                              "and (optionally) asks an LLM for prioritized recommendations.")
    app.include_router(router)

    @app.exception_handler(AuditError)
    async def audit_error_handler(_: Request, exc: AuditError) -> JSONResponse:
        return _error(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        return _error(422, "invalid_request", f"Invalid request{' (' + where + ')' if where else ''}: {first.get('msg', 'bad input')}.")

    @app.exception_handler(HTTPException)
    async def http_handler(_: Request, exc: HTTPException) -> JSONResponse:
        return _error(exc.status_code, "not_found" if exc.status_code == 404 else "http_error", str(exc.detail))

    @app.exception_handler(Exception)
    async def unexpected_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error")  # details go to the log, not to the client
        return _error(500, "internal_error", "An unexpected error occurred while running the audit.")

    return app


app = create_app()
