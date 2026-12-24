# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.13

# --- Stage 1: cài thư viện vào /app/.venv ---
FROM python:${PYTHON_VERSION}-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
# Chỉ cần file khai báo thư viện: sửa code thì layer này vẫn dùng cache.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project

# --- Stage 2: image chạy thật, không có uv và cache, không chạy bằng root ---
FROM python:${PYTHON_VERSION}-slim AS runtime
# Bỏ pip: app không dùng, mà thư viện đóng kèm trong pip hay có lỗ hổng.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && pip uninstall --yes --quiet --root-user-action=ignore pip
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
USER app
EXPOSE 8000

# Nằm sau nginx ở /api, nên khai root-path để Swagger (/api/docs) tìm đúng openapi.json.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--root-path", "/api"]
