# Stage 1: Build React + TypeScript + Tailwind SPA
FROM node:22-alpine AS frontend-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Minimal non-root FastAPI + static SPA runtime
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FRONTEND_DIST=/app/static

RUN groupadd --gid 10001 cockpit \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin cockpit

WORKDIR /app
COPY backend/pyproject.toml ./backend/
COPY backend/src ./backend/src
RUN pip install --no-cache-dir ./backend

COPY --from=frontend-build /frontend/dist /app/static
RUN chown -R cockpit:cockpit /app

USER 10001:10001
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

CMD ["uvicorn", "homelab_cockpit.app:app", "--host", "0.0.0.0", "--port", "8000"]