from pydantic import BaseModel


class Credentials(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    expires_in: int


class ConfirmationRequiredResponse(BaseModel):
    confirmation_required: bool = True


class RefreshRequest(BaseModel):
    refresh_token: str
