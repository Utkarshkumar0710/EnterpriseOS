# syntax=docker/dockerfile:1.7
# EnterpriseOS Backend — Multi-stage Production Dockerfile (Python 3.12)
# Digest pinning: in CI/CD production builds, override PYTHON_IMAGE with an immutable
# @sha256:... digest (e.g. python:3.12-slim-bookworm@sha256:<digest>).

ARG PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2

# -----------------------------------------------------------------------------
# Stage 1: Dependency builder
# -----------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy only packaging metadata and application source required for production install.
COPY pyproject.toml ./
COPY app ./app

RUN pip install --upgrade pip \
    && pip install --no-cache-dir .

# -----------------------------------------------------------------------------
# Stage 2: Minimal non-root runtime
# -----------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime

ARG APP_UID=10001
ARG APP_GID=10001

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    APP_ENV=production

WORKDIR /app

# Create dedicated non-root user and writable storage directory only.
RUN groupadd --gid "${APP_GID}" enterpriseos \
    && useradd --uid "${APP_UID}" --gid "${APP_GID}" --home-dir /nonexistent --shell /usr/sbin/nologin --no-create-home enterpriseos \
    && mkdir -p /app/var/knowledge_storage \
    && chown -R "${APP_UID}:${APP_GID}" /app/var/knowledge_storage

# Copy virtual environment and read-only application/migration files.
COPY --from=builder --chown=root:root /opt/venv /opt/venv
COPY --chown=root:root alembic.ini ./alembic.ini
COPY --chown=root:root app ./app
COPY --chown=root:root migrations ./migrations

RUN chmod -R a-w /app/app /app/migrations /app/alembic.ini

USER ${APP_UID}:${APP_GID}

EXPOSE 8000
STOPSIGNAL SIGTERM

# Exec form ensures PID 1 receives SIGTERM directly for graceful shutdown.
# Worker mode overrides CMD with: ["python", "-m", "app.workers.provisioning"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
