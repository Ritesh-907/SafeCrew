"""SafeCrew FastAPI application factory, health check, CORS, and safe error handling."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from backend.auth import get_db_dependency
from backend.config import Settings, get_settings
from backend.db import build_session_factory, create_engine_from_url, get_db_from_factory, init_db
from backend.routers import (
    auth_router,
    crew_router,
    files_router,
    projects_router,
    security_router,
)


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create and configure the SafeCrew FastAPI application."""
    settings = settings_override or get_settings()
    engine = create_engine_from_url(settings.database_url)
    session_factory = build_session_factory(engine)
    init_db(engine)

    app = FastAPI(
        title="SafeCrew API",
        version="0.1.0",
        description="Supervised AI team backend with Code Firewall and strict multi-user isolation.",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _get_db():
        yield from get_db_from_factory(session_factory)

    app.dependency_overrides[get_db_dependency] = _get_db
    if settings_override is not None:
        app.dependency_overrides[get_settings] = lambda: settings_override

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        first = errors[0] if errors else {}
        loc = " -> ".join(str(x) for x in first.get("loc", []) if x != "body")
        msg = first.get("msg", "Invalid input.")
        clean_msg = f"{loc}: {msg}" if loc else msg
        return JSONResponse(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, content={"detail": clean_msg})

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        # Never expose internal stack traces, SQL, or secret settings to clients.
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal server error occurred. Please try again."},
        )

    @app.get("/health")
    def health_check() -> dict[str, str]:
        """Verify API liveness and database connectivity for Render/deployment checks."""
        db = session_factory()
        try:
            db.execute(text("SELECT 1"))
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database connection failed.",
            ) from exc
        finally:
            db.close()

        return {
            "status": "ok",
            "database": "connected",
            "default_mode": settings.default_agent_mode,
        }

    app.include_router(auth_router.router)
    app.include_router(projects_router.router)
    app.include_router(files_router.router)
    app.include_router(crew_router.router)
    app.include_router(security_router.router)
    return app


app = create_app()
