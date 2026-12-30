ARG PYTHON_IMAGE=python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
FROM --platform=$BUILDPLATFORM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv
FROM --platform=$BUILDPLATFORM ${PYTHON_IMAGE} AS dependencies
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
ARG TARGETARCH
RUN --mount=type=cache,target=/root/.cache/uv \
    case "$TARGETARCH" in arm64) arch=aarch64 ;; amd64) arch=x86_64 ;; *) exit 1 ;; esac && \
    uv sync --locked --no-build --no-dev --no-install-project --python-platform "$arch-unknown-linux-gnu" && mkdir data

FROM ${PYTHON_IMAGE} AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=dependencies /app/.venv ./.venv
COPY --from=dependencies --chown=1000:1000 /app/data ./data
COPY --chown=1000:1000 catalog ./catalog
COPY --chown=1000:1000 overrides ./overrides
USER 1000:1000
EXPOSE 8100

FROM runtime AS development
CMD [".venv/bin/uvicorn", "catalog.api:app", "--host", "0.0.0.0", "--port", "8100", "--reload", "--reload-dir", "catalog", "--reload-dir", "overrides", "--reload-include", "*.json"]

FROM runtime AS production
CMD [".venv/bin/uvicorn", "catalog.api:app", "--host", "0.0.0.0", "--port", "8100"]
