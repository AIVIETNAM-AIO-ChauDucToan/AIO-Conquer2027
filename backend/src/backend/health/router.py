from typing import Literal

from fastapi import APIRouter

from backend.core.schemas import ApiResponse, BaseResponse
from backend.core.status_codes import HealthStatus

router = APIRouter(tags=["health"])


class HealthData(BaseResponse):
    status: Literal["ok"] = "ok"


@router.get("/health")
async def health_check() -> ApiResponse[HealthData]:
    return ApiResponse.from_status(HealthStatus.OK, HealthData())
