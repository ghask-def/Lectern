from supabase import Client, create_client
from supabase_auth.types import Session, User

from app.config import SUPABASE_ANON_KEY, SUPABASE_URL


def _new_client() -> Client:
    # The client stores the signed-in session on itself, so each call needs its
    # own client to keep one user's session from leaking into another's.
    return create_client(SUPABASE_URL, SUPABASE_ANON_KEY)


def login(email: str, password: str) -> Session:
    response = _new_client().auth.sign_in_with_password(
        {"email": email, "password": password}
    )
    return response.session


def signup(email: str, password: str) -> Session | None:
    """Returns None when Supabase requires the email to be confirmed first."""
    response = _new_client().auth.sign_up({"email": email, "password": password})
    return response.session


def refresh(refresh_token: str) -> Session:
    """Trades a refresh token for a new session once the access token has expired."""
    response = _new_client().auth.refresh_session(refresh_token)
    return response.session


def get_user(access_token: str) -> User | None:
    response = _new_client().auth.get_user(access_token)
    return response.user if response else None


def logout(access_token: str) -> None:
    """Revokes the refresh token belonging to this session only."""
    _new_client().auth.admin.sign_out(access_token, "local")
