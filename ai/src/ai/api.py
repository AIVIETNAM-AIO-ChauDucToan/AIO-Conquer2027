from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, status

from ai.manager import ModelManager, ModelNotFoundError, ModelNotPrewarmedError
from ai.schemas import (
    ModelInfo,
    PredictBatchRequest,
    PredictionResult,
    PredictRequest,
    PrewarmRequest,
)
from ai.training import DEFAULT_ARTIFACTS_DIR

router = APIRouter(prefix="/v1", tags=["models"])


def get_manager(request: Request) -> ModelManager:
    return request.app.state.manager


ManagerDep = Annotated[ModelManager, Depends(get_manager)]


@router.get("/models", response_model=list[ModelInfo])
async def list_models(manager: ManagerDep) -> list[ModelInfo]:
    return manager.list_models()


@router.get("/models/{model_name}", response_model=ModelInfo)
async def get_model(
    model_name: str,
    manager: ManagerDep,
) -> ModelInfo:
    try:
        return manager.get_model(model_name)
    except ModelNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/prewarm", response_model=ModelInfo)
async def prewarm_model(
    body: PrewarmRequest,
    manager: ManagerDep,
) -> ModelInfo:
    try:
        return await manager.prewarm(body.model_name)
    except ModelNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete("/models/{model_name}", response_model=ModelInfo)
async def unload_model(
    model_name: str,
    manager: ManagerDep,
) -> ModelInfo:
    try:
        return await manager.unload(model_name)
    except ModelNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/predict", response_model=PredictionResult)
async def predict(
    body: PredictRequest,
    manager: ManagerDep,
) -> PredictionResult:
    try:
        results = await manager.predict(
            body.model_name,
            [body.text],
            variant=body.variant,
            top_k_keywords=body.top_k_keywords,
        )
    except ModelNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ModelNotPrewarmedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return results[0]


@router.post("/predict/batch", response_model=list[PredictionResult])
async def predict_batch(
    body: PredictBatchRequest,
    manager: ManagerDep,
) -> list[PredictionResult]:
    try:
        return await manager.predict(
            body.model_name,
            body.texts,
            variant=body.variant,
            top_k_keywords=body.top_k_keywords,
        )
    except ModelNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ModelNotPrewarmedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


def create_app(artifacts_dir: Path | str | None = None) -> FastAPI:
    application = FastAPI(title="AIO-Conquer2027 AI Service", version="0.1.0")
    application.state.manager = ModelManager(artifacts_dir or DEFAULT_ARTIFACTS_DIR)

    @application.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    application.include_router(router)
    return application


app = create_app()
