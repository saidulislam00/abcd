FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .

# Railway sets PORT.
CMD ["sh", "-c", "uv run --no-sync uvicorn app.main:app --no-access-log --host 0.0.0.0 --port ${PORT:-8000}"]
