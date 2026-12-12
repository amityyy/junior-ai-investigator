# Single container: FastAPI serves the API and the built React UI on one port.
# State (SQLite + uploads) lives in /app/state, which is empty on every new container,
# so each start loads the 50 saved AI assessments again.

FROM node:22-bookworm-slim AS ui
WORKDIR /app
# The UI build generates its API types from ../contracts/openapi.json and reads ../contracts/examples.
COPY contracts/ contracts/
COPY frontend/package.json frontend/package-lock.json frontend/.npmrc frontend/
RUN npm --prefix frontend ci --no-audit --no-fund
COPY frontend/ frontend/
RUN npm --prefix frontend run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt pyproject.toml README.md ./
COPY src/ src/
RUN pip install -r requirements.txt
# Runtime data is read relative to /app (data/sample_cases.csv, data/assessments/replay.json, ...).
COPY data/ data/
COPY --from=ui /app/frontend/dist frontend/dist
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/state \
    && chown -R app:app /app/state
USER app
ENV INVESTIGATOR_SQLITE_PATH=/app/state/investigator.sqlite3 \
    INVESTIGATOR_DOCUMENTS_DIR=/app/state/documents \
    OPENAI_MODEL=gpt-5.4-mini-2026-03-17 \
    PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "python -m investigator load-replay && exec uvicorn investigator.api:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips '*'"]
