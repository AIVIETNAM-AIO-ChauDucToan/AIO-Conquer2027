from pydantic import BaseModel, ConfigDict, Field

from backend.core.status_codes import StatusCode


class BaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class BaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ApiResponse[T](BaseResponse):
    code: str
    message: str
    data: T

    @classmethod
    def from_status(cls, status: StatusCode, data: T, message: str | None = None) -> ApiResponse[T]:
        return cls(
            code=status.code, message=status.message if message is None else message, data=data
        )


class ErrorDetail(BaseResponse):
    field: str | None = None
    type: str | None = None
    message: str


class ErrorResponse(BaseResponse):
    code: str
    message: str
    errors: list[ErrorDetail] = Field(default_factory=list)
