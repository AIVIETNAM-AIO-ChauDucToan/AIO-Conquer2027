from fastapi import APIRouter, Depends

from backend.auth.dependencies import (
    get_current_user,
    get_user_repository,
    require_admin,
    require_user,
)
from backend.auth.repository import UserRepository
from backend.auth.schemas import RegisterRequest, UserPublic
from backend.auth.service import UserConflict, register_user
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
credentials_errors = {AuthStatus.INVALID_CREDENTIALS.http_status: {"model": ErrorResponse}}
role_errors = {
    **credentials_errors,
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


@router.get("/me", responses=credentials_errors)
async def me(user: UserPublic = Depends(get_current_user)) -> ApiResponse[UserPublic]:
    return ApiResponse.from_status(AuthStatus.AUTHENTICATED, user)


@router.get("/user", responses=role_errors)
async def user_access(user: UserPublic = Depends(require_user)) -> ApiResponse[UserPublic]:
    return ApiResponse.from_status(AuthStatus.AUTHENTICATED, user)


@router.get("/admin", responses=role_errors)
async def admin(user: UserPublic = Depends(require_admin)) -> ApiResponse[UserPublic]:
    return ApiResponse.from_status(AuthStatus.AUTHENTICATED, user)
