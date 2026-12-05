from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import csrf_protect, current_session, current_user, get_limiter
from app.api.schemas import LoginIn, RegisterIn, SessionOut, UserOut
from app.config import Settings, get_settings
from app.db.models import AuthSession, User
from app.db.session import get_db
from app.security.ratelimit import RateLimiter, client_ip
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )


def _session_out(user: User, session: AuthSession) -> SessionOut:
    return SessionOut(user=UserOut(id=user.id, email=user.email), csrf_token=session.csrf_token)


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=SessionOut)
def register(
    body: RegisterIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    limiter: RateLimiter = Depends(get_limiter),
) -> SessionOut:
    limiter.check("register", client_ip(request), 10, 3600)
    try:
        user = auth_service.register_user(db, body.email, body.password.get_secret_value())
    except auth_service.EmailTakenError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Diese E-Mail ist bereits registriert."
        ) from None
    token, session = auth_service.create_session(db, user.id, settings)
    _set_cookie(response, token, settings)
    return _session_out(user, session)


@router.post("/login", response_model=SessionOut)
def login(
    body: LoginIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    limiter: RateLimiter = Depends(get_limiter),
) -> SessionOut:
    limiter.check("login-ip", client_ip(request), 30, 300)
    limiter.check("login-email", auth_service.normalize_email(body.email), 10, 900)
    user = auth_service.authenticate(db, body.email, body.password.get_secret_value())
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-Mail oder Passwort ist falsch.")
    # Alte Sitzung verwerfen (Session-Fixation) und neue ausstellen.
    auth_service.delete_session(db, request.cookies.get(settings.session_cookie_name))
    token, session = auth_service.create_session(db, user.id, settings)
    _set_cookie(response, token, settings)
    return _session_out(user, session)


@router.get("/session", response_model=SessionOut)
def session_info(
    user: User = Depends(current_user), session: AuthSession = Depends(current_session)
) -> SessionOut:
    return _session_out(user, session)


@router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(csrf_protect)]
)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    auth_service.delete_session(db, request.cookies.get(settings.session_cookie_name))
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
