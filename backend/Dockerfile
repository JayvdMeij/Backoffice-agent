FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Dependencies first, so a code change does not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY src ./src
RUN uv sync --locked --no-dev --no-editable

RUN useradd --system --no-create-home app && mkdir /outbox && chown app /outbox
USER app

EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "draftline.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
