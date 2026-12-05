import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from app.api.errors import install_error_handlers
from app.api.router import api_router
from app.config import get_settings
from app.logging_utils import configure_logging

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    app = FastAPI(
        title="Laufbestzeiten API",
        version="0.1.0",
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )
    install_error_handlers(app)

    @app.middleware("http")
    async def security(request: Request, call_next):  # type: ignore[no-untyped-def]
        # Zusätzlicher CSRF-Schutz: Cross-Origin-Schreibzugriffe aus dem Browser ablehnen.
        origin = request.headers.get("origin")
        if request.method in UNSAFE and origin and origin.rstrip("/") not in settings.origins:
            return JSONResponse({"detail": "Origin nicht erlaubt."}, status_code=403)
        response: Response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception) -> JSONResponse:
        logging.getLogger(__name__).error("Unbehandelter Fehler: %s", type(exc).__name__)
        return JSONResponse({"detail": "Interner Fehler.", "code": "internal"}, status_code=500)

    app.include_router(api_router)
    return app


app = create_app()
