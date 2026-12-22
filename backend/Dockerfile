# Build from the root of the repository: docker build -f backend/Dockerfile .
FROM python:3.12-slim
LABEL org.opencontainers.image.source=https://github.com/JayvdMeij/Backoffice-agent
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Dependencies first, so a code change does not reinstall them.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY backend/src ./src
RUN uv sync --locked --no-dev --no-editable

# Settings point to ../evals and ../fixtures, seen from /app. Read only for the application.
COPY evals /evals
COPY fixtures /fixtures

RUN useradd --system --no-create-home --uid 1000 app \
    && mkdir /outbox /.cache && chown app /outbox /.cache
USER app

EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "draftline.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
