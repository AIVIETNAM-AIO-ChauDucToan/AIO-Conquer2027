from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.core.schemas import ErrorDetail, ErrorResponse
from backend.core.status_codes import StatusCode, SystemStatus


class AppError(Exception):
    def __init__(
        self,
        status: StatusCode,
        message: str | None = None,
        errors: list[ErrorDetail] | None = None,
        headers: dict[str, str] | None = None,
    ):
        self.status = status
        self.message = status.message if message is None else message
        self.errors = [] if errors is None else errors
        self.headers = headers
        super().__init__(self.message)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        body = ErrorResponse(code=exc.status.code, message=exc.message, errors=exc.errors)
        return JSONResponse(
            body.model_dump(), status_code=exc.status.http_status, headers=exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errors = [
            ErrorDetail(field=".".join(map(str, err["loc"])), type=err["type"], message=err["msg"])
            for err in exc.errors()
        ]
        return await app_error(request, AppError(SystemStatus.VALIDATION_ERROR, errors=errors))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        status = {
            400: SystemStatus.BAD_REQUEST,
            404: SystemStatus.NOT_FOUND,
            405: SystemStatus.METHOD_NOT_ALLOWED,
        }.get(exc.status_code, SystemStatus.INTERNAL_ERROR)
        return await app_error(request, AppError(status, headers=dict(exc.headers or {})))

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        return await app_error(request, AppError(SystemStatus.INTERNAL_ERROR))
