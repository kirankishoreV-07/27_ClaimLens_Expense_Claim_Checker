# ClaimLens API image. Build: docker compose up --build
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY db ./db
COPY policy ./policy
COPY data ./data
COPY predictions ./predictions
RUN uv sync --frozen --no-dev
ARG GIT_SHA=unknown
ENV GIT_SHA=${GIT_SHA}
RUN useradd --create-home app && chown -R app /app/data
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD python -c "import urllib.request,sys; sys.exit(urllib.request.urlopen('http://127.0.0.1:' + __import__('os').environ.get('PORT','8000') + '/health').status != 200)"
CMD ["sh", "-c", "claimlens setup && claimlens serve --host 0.0.0.0 --port ${PORT:-8000}"]
