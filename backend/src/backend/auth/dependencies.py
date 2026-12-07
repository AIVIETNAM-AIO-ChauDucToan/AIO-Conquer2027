from base64 import b64decode

from fastapi import Depends, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.security.utils import get_authorization_scheme_param

from backend.auth.repository import SqlAlchemyUserRepository, UserRepository
from backend.auth.schemas import UserPublic
from backend.auth.service import authenticate_user
from backend.core.db import AsyncSession, get_session
from backend.core.enums import UserRole
from backend.core.exceptions import AppError
from backend.core.status_codes import AuthStatus


def unauthorized() -> AppError:
    return AppError(AuthStatus.INVALID_CREDENTIALS, headers={"WWW-Authenticate": "Basic"})


class BasicCredentials(HTTPBasic):
    """Accept UTF-8 so every registered email and password can be used to log in."""

    async def __call__(self, request: Request) -> HTTPBasicCredentials:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        if scheme.lower() != "basic":
            raise unauthorized()
        try:
            decoded = b64decode(token, validate=True).decode("utf-8")
        except ValueError:
            raise unauthorized() from None
        email, separator, password = decoded.partition(":")
        if not separator or not email or "\x00" in email:
            raise unauthorized()
        return HTTPBasicCredentials(username=email, password=password)


basic = BasicCredentials(auto_error=False)


def get_user_repository(
    session: AsyncSession = Depends(get_session, scope="function"),
) -> UserRepository:
    return SqlAlchemyUserRepository(session)


async def get_current_user(
    credentials: HTTPBasicCredentials = Depends(basic),
    users: UserRepository = Depends(get_user_repository),
) -> UserPublic:
    user = await authenticate_user(users, credentials.username, credentials.password)
    if user is None:
        raise unauthorized()
    return user


def require_roles(*roles: UserRole):
    async def check(user: UserPublic = Depends(get_current_user)) -> UserPublic:
        if user.role not in roles:
            raise AppError(AuthStatus.INSUFFICIENT_PERMISSIONS)
        return user

    return check


require_admin = require_roles(UserRole.ADMIN)
require_user = require_roles(UserRole.USER, UserRole.ADMIN)
