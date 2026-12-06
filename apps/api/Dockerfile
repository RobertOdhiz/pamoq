FROM python:3.12-slim-bookworm

RUN pip install --no-cache-dir uv==0.13.8
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 \
    # Fewer malloc arenas: a single-process async server doesn't need one per thread, and each
    # arena holds on to freed memory. Saves 50–150 MB on a busy api.
    MALLOC_ARENA_MAX=2

# Install dependencies first so code changes don't invalidate this layer
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project --no-dev

COPY src ./src
RUN uv sync --frozen --no-dev

# Run as an unprivileged user; uploads and dlt state live in volumes it owns
RUN useradd --system --uid 10001 pamoq && mkdir -p /data/uploads /data/dlt && chown -R pamoq /data
USER pamoq

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "pamoq.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--no-access-log"]
