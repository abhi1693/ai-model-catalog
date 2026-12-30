FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-build --no-dev --no-install-project && useradd --create-home catalog && mkdir data && chown catalog data
COPY --chown=catalog:catalog catalog ./catalog
COPY --chown=catalog:catalog overrides ./overrides
USER catalog
CMD [".venv/bin/uvicorn", "catalog.api:app", "--host", "0.0.0.0", "--port", "8100", "--reload", "--reload-dir", "catalog", "--reload-dir", "overrides", "--reload-include", "*.json"]
