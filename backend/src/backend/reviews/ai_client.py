import os
import re

import httpx
from pydantic import TypeAdapter, ValidationError

from backend.core.exceptions import AppError
from backend.core.status_codes import AiStatus
from backend.reviews.schemas import AiDatasetVariant, AiModelInfo, AiPredictionResult

MODEL_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SINGLE_TIMEOUT_SECONDS = 5.0
BATCH_TIMEOUT_SECONDS = 60.0
MANAGEMENT_TIMEOUT_SECONDS = 30.0

_MODEL_LIST_ADAPTER = TypeAdapter(list[AiModelInfo])
_PREDICTION_LIST_ADAPTER = TypeAdapter(list[AiPredictionResult])


def _extract_error_detail(response: httpx.Response, fallback: str) -> str:
    try:
        payload = response.json()
    except ValueError:
        return fallback
    if isinstance(payload, dict):
        detail = payload.get("detail")
        if isinstance(detail, str) and detail.strip():
            return detail.strip()
    return fallback


class AiClient:
    """Async HTTP client for the standalone AI classification service."""

    def __init__(self, base_url: str | None, http_client: httpx.AsyncClient | None = None):
        stripped = base_url.strip() if base_url else ""
        self.base_url: str | None = stripped.rstrip("/") if stripped else None
        self._http = http_client

    @classmethod
    def from_env(cls, http_client: httpx.AsyncClient | None = None) -> AiClient:
        return cls(os.environ.get("AI_SERVICE_URL"), http_client=http_client)

    @property
    def is_configured(self) -> bool:
        return self.base_url is not None

    def _validate_model_name(self, model_name: str) -> str:
        if not MODEL_NAME_PATTERN.fullmatch(model_name):
            raise AppError(AiStatus.MODEL_NOT_FOUND)
        return model_name

    async def _request(
        self, method: str, path: str, *, json: dict[str, object] | None = None, timeout: float
    ) -> object:
        if not self.is_configured:
            raise AppError(AiStatus.SERVICE_UNAVAILABLE, "AI service URL is not configured")

        try:
            if self._http is not None:
                response = await self._http.request(method, path, json=json, timeout=timeout)
            else:
                assert self.base_url is not None
                async with httpx.AsyncClient(base_url=self.base_url) as client:
                    response = await client.request(method, path, json=json, timeout=timeout)
        except httpx.HTTPError as exc:
            raise AppError(AiStatus.SERVICE_UNAVAILABLE, "AI service request failed") from exc

        if response.status_code == 404:
            raise AppError(
                AiStatus.MODEL_NOT_FOUND,
                _extract_error_detail(response, AiStatus.MODEL_NOT_FOUND.message),
            )
        if response.status_code == 409:
            raise AppError(
                AiStatus.MODEL_NOT_LOADED,
                _extract_error_detail(response, AiStatus.MODEL_NOT_LOADED.message),
            )
        if response.status_code >= 500 or not 200 <= response.status_code < 300:
            raise AppError(
                AiStatus.SERVICE_UNAVAILABLE,
                _extract_error_detail(response, AiStatus.SERVICE_UNAVAILABLE.message),
            )

        try:
            return response.json()
        except ValueError as exc:
            raise AppError(
                AiStatus.SERVICE_UNAVAILABLE, "Invalid response from AI service"
            ) from exc

    async def list_models(self) -> list[AiModelInfo]:
        payload = await self._request("GET", "/v1/models", timeout=MANAGEMENT_TIMEOUT_SECONDS)
        try:
            return _MODEL_LIST_ADAPTER.validate_python(payload)
        except ValidationError as exc:
            raise AppError(
                AiStatus.SERVICE_UNAVAILABLE, "Invalid response from AI service"
            ) from exc

    async def get_model(self, model_name: str) -> AiModelInfo:
        safe_name = self._validate_model_name(model_name)
        payload = await self._request(
            "GET", f"/v1/models/{safe_name}", timeout=MANAGEMENT_TIMEOUT_SECONDS
        )
        try:
            return AiModelInfo.model_validate(payload)
        except ValidationError as exc:
            raise AppError(
                AiStatus.SERVICE_UNAVAILABLE, "Invalid response from AI service"
            ) from exc

    async def prewarm(self, model_name: str) -> AiModelInfo:
        safe_name = self._validate_model_name(model_name)
        payload = await self._request(
            "POST",
            "/v1/prewarm",
            json={"model_name": safe_name},
            timeout=MANAGEMENT_TIMEOUT_SECONDS,
        )
        try:
            return AiModelInfo.model_validate(payload)
        except ValidationError as exc:
            raise AppError(
                AiStatus.SERVICE_UNAVAILABLE, "Invalid response from AI service"
            ) from exc

    async def unload(self, model_name: str) -> AiModelInfo:
        safe_name = self._validate_model_name(model_name)
        payload = await self._request(
            "DELETE", f"/v1/models/{safe_name}", timeout=MANAGEMENT_TIMEOUT_SECONDS
        )
        try:
            return AiModelInfo.model_validate(payload)
        except ValidationError as exc:
            raise AppError(
                AiStatus.SERVICE_UNAVAILABLE, "Invalid response from AI service"
            ) from exc

    async def predict(
        self,
        model_name: str,
        text: str,
        *,
        variant: AiDatasetVariant = "augmented",
        top_k_keywords: int = 5,
    ) -> AiPredictionResult:
        safe_name = self._validate_model_name(model_name)
        payload = await self._request(
            "POST",
            "/v1/predict",
            json={
                "model_name": safe_name,
                "text": text,
                "variant": variant,
                "top_k_keywords": top_k_keywords,
            },
            timeout=SINGLE_TIMEOUT_SECONDS,
        )
        try:
            return AiPredictionResult.model_validate(payload)
        except ValidationError as exc:
            raise AppError(
                AiStatus.SERVICE_UNAVAILABLE, "Invalid response from AI service"
            ) from exc

    async def predict_batch(
        self,
        model_name: str,
        texts: list[str],
        *,
        variant: AiDatasetVariant = "augmented",
        top_k_keywords: int = 5,
    ) -> list[AiPredictionResult]:
        safe_name = self._validate_model_name(model_name)
        payload = await self._request(
            "POST",
            "/v1/predict/batch",
            json={
                "model_name": safe_name,
                "texts": texts,
                "variant": variant,
                "top_k_keywords": top_k_keywords,
            },
            timeout=BATCH_TIMEOUT_SECONDS,
        )
        try:
            results = _PREDICTION_LIST_ADAPTER.validate_python(payload)
        except ValidationError as exc:
            raise AppError(
                AiStatus.SERVICE_UNAVAILABLE, "Invalid response from AI service"
            ) from exc
        if len(results) != len(texts):
            raise AppError(
                AiStatus.SERVICE_UNAVAILABLE,
                "AI service returned mismatched batch prediction count",
            )
        return results
