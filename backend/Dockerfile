FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY alembic.ini ./
COPY migrations ./migrations
RUN uv sync --frozen --no-dev

FROM python:3.13-slim
WORKDIR /app
# LightGBM links against the OpenMP runtime at import time.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home app
COPY --from=build /app /app
ENV PATH="/app/.venv/bin:$PATH" COPILOT_ENV=prod
USER app
EXPOSE 8000
CMD ["uvicorn", "copilot.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
