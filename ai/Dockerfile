# Build from the repository root to share the root .dockerignore.
FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

FROM python:3.14.9-slim
COPY --from=uv /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    AI_DATA_DIR=/app/ai/data \
    AI_ARTIFACTS_DIR=/app/ai/artifacts \
    AI_NOTEBOOKS_DATA_DIR=/app/notebooks/data \
    HF_HOME=/app/ai/data/hf_cache
WORKDIR /app/ai

# Install locked dependencies before copying the source so code edits reuse this layer.
COPY ai/pyproject.toml ai/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project

COPY ai ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev

RUN useradd --create-home --uid 10001 aio \
    && mkdir -p /app/ai/data /app/ai/artifacts \
    && chown -R aio:aio /app/ai/data /app/ai/artifacts
USER aio
ENV PATH="/app/ai/.venv/bin:$PATH"
EXPOSE 8001
CMD ["uvicorn", "ai.api:app", "--host", "0.0.0.0", "--port", "8001"]
