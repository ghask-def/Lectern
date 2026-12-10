from fastapi import APIRouter, Depends, HTTPException, status
from supabase_auth.errors import AuthError, AuthRetryableError
from supabase_auth.types import Session

from app.auth import service
from app.auth.dependencies import access_token
from app.auth.schemas import (
    ConfirmationRequiredResponse,
    Credentials,
    RefreshRequest,
    TokenResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _to_token_response(session: Session) -> TokenResponse:
    return TokenResponse(
        access_token=session.access_token,
        refresh_token=session.refresh_token,
        expires_in=session.expires_in,
    )


def _auth_http_error(error: AuthError, default_status: int) -> HTTPException:
    """Turns a Supabase auth error into a response the frontend can map by `code`."""
    if isinstance(error, AuthRetryableError):
        return HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {"code": "auth_unavailable", "message": error.message},
        )
    code = error.code
    status_code = (
        status.HTTP_429_TOO_MANY_REQUESTS
        if code and code.startswith("over_")
        else default_status
    )
    return HTTPException(status_code, {"code": code, "message": error.message})


@router.post("/login")
def login(credentials: Credentials) -> TokenResponse:
    try:
        session = service.login(credentials.email, credentials.password)
    except AuthError as error:
        raise _auth_http_error(error, status.HTTP_401_UNAUTHORIZED)
    return _to_token_response(session)


@router.post("/signup")
def signup(credentials: Credentials) -> TokenResponse | ConfirmationRequiredResponse:
    try:
        session = service.signup(credentials.email, credentials.password)
    except AuthError as error:
        raise _auth_http_error(error, status.HTTP_400_BAD_REQUEST)
    if session is None:
        return ConfirmationRequiredResponse()
    return _to_token_response(session)


@router.post("/refresh")
def refresh(request: RefreshRequest) -> TokenResponse:
    try:
        session = service.refresh(request.refresh_token)
    except AuthError as error:
        raise _auth_http_error(error, status.HTTP_401_UNAUTHORIZED)
    if session is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "invalid_session", "message": "Your session has expired. Log in again."},
        )
    return _to_token_response(session)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(token: str = Depends(access_token)) -> None:
    try:
        service.logout(token)
    except AuthError as error:
        raise _auth_http_error(error, status.HTTP_401_UNAUTHORIZED)
