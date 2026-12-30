FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.13-slim AS build
COPY --from=uv /uv /bin/uv
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --compile-bytecode --link-mode copy

FROM python:3.13-slim
RUN useradd --system --uid 10001 app && install -d -o app /data
WORKDIR /srv
COPY --from=build /srv/.venv .venv
COPY app app
COPY data data
COPY frontend frontend
ENV PATH=/srv/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 GAP_DB=/data/gaps.db
USER app
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD ["python", "-c", "import os, urllib.request as u; u.urlopen('http://127.0.0.1:' + os.getenv('PORT', '8000') + '/healthz', timeout=2)"]
# Hosts such as Render choose the port.
CMD ["sh", "-c", "exec uvicorn --factory app.main:create_app --host 0.0.0.0 --port ${PORT:-8000}"]
