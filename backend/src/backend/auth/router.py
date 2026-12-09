from fastapi import APIRouter, Depends, Request, Response

from backend.auth.dependencies import (
    get_current_user,
    get_session_repository,
    get_user_repository,
    refresh_digest,
    require_admin,
    require_user,
    unauthorized,
)
from backend.auth.rate_limit import login_rate_limiter
from backend.auth.repository import AuthSessionRepository, UserRepository
from backend.auth.schemas import LoginRequest, RegisterRequest, SessionTokens, UserPublic
from backend.auth.service import UserConflict, authenticate_user, register_user
from backend.auth.sessions import (
    TokenLifetimes,
    get_token_lifetimes,
    issue_session,
    rotate_session,
    utc_now,
)
from backend.core.exceptions import AppError
from backend.core.schemas import ApiResponse, ErrorResponse
from backend.core.status_codes import AuthStatus, SystemStatus

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
    responses={
        SystemStatus.DATABASE_UNAVAILABLE.http_status: {"model": ErrorResponse},
    },
)
token_errors = {AuthStatus.INVALID_TOKEN.http_status: {"model": ErrorResponse}}
role_errors = {
    **token_errors,
    AuthStatus.INSUFFICIENT_PERMISSIONS.http_status: {"model": ErrorResponse},
}


@router.post(
    "/register",
    status_code=AuthStatus.REGISTERED.http_status,
    responses={
        AuthStatus.ACCOUNT_CONFLICT.http_status: {"model": ErrorResponse},
        SystemStatus.VALIDATION_ERROR.http_status: {"model": ErrorResponse},
    },
)
async def register(
    body: RegisterRequest,
    users: UserRepository = Depends(get_user_repository),
) -> ApiResponse[UserPublic]:
    try:
        user = await register_user(
            users, body.username, body.email, body.password.get_secret_value()
        )
    except UserConflict:
        raise AppError(AuthStatus.ACCOUNT_CONFLICT) from None
    return ApiResponse.from_status(AuthStatus.REGISTERED, user)


@router.post(
    "/login",
    responses={
        AuthStatus.INVALID_CREDENTIALS.http_status: {"model": ErrorResponse},
        AuthStatus.RATE_LIMITED.http_status: {"model": ErrorResponse},
    },
)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    users: UserRepository = Depends(get_user_repository),
    sessions: AuthSessionRepository = Depends(get_session_repository),
    lifetimes: TokenLifetimes = Depends(get_token_lifetimes),
) -> ApiResponse[SessionTokens]:
    client_ip = request.client.host if request.client else "unknown"
    retry_after = login_rate_limiter.retry_after(client_ip, body.email)
    if retry_after is not None:
        raise AppError(AuthStatus.RATE_LIMITED, headers={"Retry-After": str(retry_after)})

    user = await authenticate_user(users, body.email, body.password.get_secret_value())
    if user is None:
        retry_after = login_rate_limiter.record_failure(client_ip, body.email)
        if retry_after is not None:
            raise AppError(AuthStatus.RATE_LIMITED, headers={"Retry-After": str(retry_after)})
        raise AppError(AuthStatus.INVALID_CREDENTIALS)
    login_rate_limiter.reset(client_ip, body.email)
    response.headers["Cache-Control"] = "no-store"
    return ApiResponse.from_status(
        AuthStatus.AUTHENTICATED, issue_session(sessions, user, lifetimes)
    )


@router.post("/refresh", responses=token_errors)
async def refresh(
    response: Response,
    digest: str = Depends(refresh_digest),
    sessions: AuthSessionRepository = Depends(get_session_repository),
    lifetimes: TokenLifetimes = Depends(get_token_lifetimes),
) -> ApiResponse[SessionTokens]:
    tokens = await rotate_session(sessions, digest, lifetimes)
    if tokens is None:
        raise unauthorized()
    response.headers["Cache-Control"] = "no-store"
    return ApiResponse.from_status(AuthStatus.AUTHENTICATED, tokens)


@router.post("/logout", status_code=204, responses=token_errors)
async def logout(
    digest: str = Depends(refresh_digest),
    sessions: AuthSessionRepository = Depends(get_session_repository),
) -> None:
    if not await sessions.revoke(digest, utc_now()):
        raise unauthorized()


@router.get("/me", responses=token_errors)
async def me(user: UserPublic = Depends(get_current_user)) -> ApiResponse[UserPublic]:
    return ApiResponse.from_status(AuthStatus.AUTHENTICATED, user)


@router.get("/user", responses=role_errors)
async def user_access(user: UserPublic = Depends(require_user)) -> ApiResponse[UserPublic]:
    return ApiResponse.from_status(AuthStatus.AUTHENTICATED, user)


@router.get("/admin", responses=role_errors)
async def admin(user: UserPublic = Depends(require_admin)) -> ApiResponse[UserPublic]:
    return ApiResponse.from_status(AuthStatus.AUTHENTICATED, user)
