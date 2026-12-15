# QA Agent: API + built dashboard + Playwright Chromium in one image.
FROM node:22-bookworm-slim AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci || npm install
COPY frontend/ ./
RUN npm run build

FROM mcr.microsoft.com/playwright/python:v1.55.0-noble
ENV UV_LINK_MODE=copy PYTHONUNBUFFERED=1 QA_AGENT_DATA_DIR=/data QA_AGENT_RUNS_DIR=/data/runs
COPY --from=ghcr.io/astral-sh/uv:0.8.17 /uv /usr/local/bin/uv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock backend/
RUN cd backend && uv sync --frozen --no-dev --no-install-project
COPY backend/ backend/
RUN cd backend && uv sync --frozen --no-dev && uv run playwright install chromium
COPY demo-apps/ demo-apps/
COPY test_cases/ test_cases/
COPY configs/ configs/
COPY --from=web /app/frontend/dist frontend/dist
ENV PORT=8000
EXPOSE 8000 7860
WORKDIR /app/backend
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/health', timeout=3)" || exit 1
CMD ["sh", "-c", "uv run --no-dev qa serve --host 0.0.0.0 --port ${PORT:-8000}"]
