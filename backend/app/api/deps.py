import hmac
from collections.abc import Callable
from functools import lru_cache

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import AuthSession, User
from app.db.session import get_db
from app.providers.base import ActivityProvider
from app.providers.registry import get_provider as _default_provider
from app.security.crypto import TokenCipher
from app.security.ratelimit import MemoryBackend, RateLimiter, RedisBackend
from app.services import auth as auth_service
from app.worker.dispatch import CeleryDispatcher, JobDispatcher

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@lru_cache
def _cipher(keys: str) -> TokenCipher:
    return TokenCipher(keys)


def get_cipher(settings: Settings = Depends(get_settings)) -> TokenCipher:
    return _cipher(settings.token_encryption_keys)


def get_provider() -> ActivityProvider:
    return _default_provider()


def get_dispatcher() -> JobDispatcher:
    return CeleryDispatcher()


@lru_cache
def _limiter(url: str, enabled: bool, memory_only: bool) -> RateLimiter:
    backend = MemoryBackend() if memory_only else RedisBackend(url)
    return RateLimiter(backend, enabled)


def get_limiter(settings: Settings = Depends(get_settings)) -> RateLimiter:
    return _limiter(settings.redis_url, settings.rate_limit_enabled, settings.app_env == "test")


def current_session(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthSession:
    row = auth_service.resolve_session(db, request.cookies.get(settings.session_cookie_name))
    if row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nicht angemeldet.")
    return row


def current_user(
    session: AuthSession = Depends(current_session), db: Session = Depends(get_db)
) -> User:
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nicht angemeldet.")
    return user


def csrf_protect(request: Request, session: AuthSession = Depends(current_session)) -> None:
    """Pro Sitzung gespeichertes CSRF-Token muss im Header X-CSRF-Token mitgesendet werden."""
    if request.method in UNSAFE_METHODS:
        supplied = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(supplied.encode(), session.csrf_token.encode()):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Ungültiges CSRF-Token.")


def limit(scope: str, per: int, window_seconds: int) -> Callable[..., None]:
    def dep(
        limiter: RateLimiter = Depends(get_limiter),
        user: User = Depends(current_user),
    ) -> None:
        limiter.check(scope, str(user.id), per, window_seconds)

    return dep
