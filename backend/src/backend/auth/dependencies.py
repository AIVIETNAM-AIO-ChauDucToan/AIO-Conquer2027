from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.auth.repository import AuthSessionRepository, SqlAlchemyUserRepository, UserRepository
from backend.auth.schemas import RefreshRequest, UserPublic
from backend.auth.sessions import TOKEN_FORMAT, token_digest, utc_now
from backend.core.db import AsyncSession, get_session
from backend.core.enums import UserRole
from backend.core.exceptions import AppError
from backend.core.status_codes import AuthStatus


def unauthorized() -> AppError:
    return AppError(AuthStatus.INVALID_TOKEN, headers={"WWW-Authenticate": "Bearer"})


bearer = HTTPBearer(auto_error=False)


def access_digest(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    if credentials is None or not TOKEN_FORMAT.fullmatch(credentials.credentials):
        raise unauthorized()
    return token_digest(credentials.credentials)


def refresh_digest(body: RefreshRequest) -> str:
    token = body.refresh_token.get_secret_value()
    if not TOKEN_FORMAT.fullmatch(token):
        raise unauthorized()
    return token_digest(token)


def get_user_repository(
    session: AsyncSession = Depends(get_session, scope="function"),
) -> UserRepository:
    return SqlAlchemyUserRepository(session)


def get_session_repository(
    session: AsyncSession = Depends(get_session, scope="function"),
) -> AuthSessionRepository:
    return AuthSessionRepository(session)


async def get_current_user(
    digest: str = Depends(access_digest),
    sessions: AuthSessionRepository = Depends(get_session_repository),
) -> UserPublic:
    user = await sessions.user_for_access(digest, utc_now())
    if user is None:
        raise unauthorized()
    return UserPublic.from_entity(user)


def require_roles(*roles: UserRole):
    async def check(user: UserPublic = Depends(get_current_user)) -> UserPublic:
        if user.role not in roles:
            raise AppError(AuthStatus.INSUFFICIENT_PERMISSIONS)
        return user

    return check


require_admin = require_roles(UserRole.ADMIN)
require_user = require_roles(UserRole.USER, UserRole.ADMIN)
