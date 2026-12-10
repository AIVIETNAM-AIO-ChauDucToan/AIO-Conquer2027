from typing import Annotated, Literal

from pydantic import EmailStr, Field, SecretStr, StringConstraints

from backend.auth.models import User
from backend.core.enums import UserRole
from backend.core.schemas import BaseRequest, BaseResponse


class AccountIdentity(BaseRequest):
    username: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[^\x00]+$"
        ),
    ]
    email: EmailStr = Field(max_length=255)


class RegisterRequest(AccountIdentity):
    password: SecretStr = Field(min_length=8, max_length=256)


class LoginRequest(BaseRequest):
    # Keep the email spelling for existing accounts that predate normalization.
    email: Annotated[str, StringConstraints(min_length=1, max_length=255, pattern=r"^[^\x00]+$")]
    password: SecretStr = Field(max_length=256)


class RefreshRequest(BaseRequest):
    refresh_token: SecretStr


class UserPublic(BaseResponse):
    id: int
    username: str
    email: str
    role: UserRole

    @classmethod
    def from_entity(cls, user: User) -> UserPublic:
        return cls(id=user.id, username=user.username, email=user.email, role=UserRole(user.role))


class SessionTokens(BaseResponse):
    user: UserPublic
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
