from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from supabase_auth.errors import AuthError, AuthRetryableError
from supabase_auth.types import User

from app.auth import service

_bearer = HTTPBearer(auto_error=False)


def access_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    if credentials is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "not_authenticated", "message": "Log in to continue."},
        )
    return credentials.credentials


def current_user(token: str = Depends(access_token)) -> User:
    try:
        user = service.get_user(token)
    except AuthRetryableError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {"code": "auth_unavailable", "message": "Sign-in is temporarily unavailable."},
        )
    except AuthError:
        user = None

    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "invalid_session", "message": "Your session has expired. Log in again."},
        )
    return user
