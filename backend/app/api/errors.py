from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.providers.base import ProviderError

_STATUS = {
    "auth_failed": 400,
    "mfa_invalid": 400,
    "mfa_expired": 409,
    "not_connected": 409,
    "session_expired": 409,
    "invalid_file": 422,
    "rate_limited": 429,
    "unavailable": 502,
    "internal": 500,
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ProviderError)
    async def provider_error(_: Request, exc: ProviderError) -> JSONResponse:
        return JSONResponse(
            {"detail": exc.message, "code": exc.code}, status_code=_STATUS.get(exc.code, 500)
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Standardantwort würde die eingegebenen Werte (z. B. Passwörter) zurückspiegeln.
        errors = [
            {
                "loc": [str(p) for p in e.get("loc", ())],
                "msg": e.get("msg", ""),
                "type": e.get("type", ""),
            }
            for e in exc.errors()
        ]
        return JSONResponse(
            {"detail": "Ungültige Eingabe.", "code": "validation_error", "errors": errors},
            status_code=422,
        )
