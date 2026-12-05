from fastapi import APIRouter

from app.api import routes_auth, routes_data, routes_garmin

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(routes_auth.router)
api_router.include_router(routes_garmin.router)
api_router.include_router(routes_data.imports_router)
api_router.include_router(routes_data.jobs_router)
api_router.include_router(routes_data.activities_router)
api_router.include_router(routes_data.account_router)


@api_router.get("/health", tags=["ops"])
def health() -> dict[str, str]:
    return {"status": "ok"}
