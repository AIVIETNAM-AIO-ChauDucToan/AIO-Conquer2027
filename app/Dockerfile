# Build from the repository root to share the root .dockerignore.
FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

FROM python:3.14.9-slim
COPY --from=uv /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app/app

# Install locked dependencies before copying the source so code edits reuse this layer.
COPY app/pyproject.toml app/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-install-project

COPY app ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked

RUN useradd --create-home --uid 10001 aio
USER aio
ENV PATH="/app/app/.venv/bin:$PATH"
EXPOSE 4173
CMD ["app", "--server.address", "0.0.0.0", "--server.port", "4173", "--server.headless", "true", "--server.fileWatcherType", "none", "--browser.gatherUsageStats", "false"]
