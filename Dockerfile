FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build

COPY --from=ghcr.io/astral-sh/uv:0.13.1@sha256:4a1f3666816dafadd20ceb71eac9a7d56d7ef30279f7d64048519ab901ada336 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

LABEL org.opencontainers.image.source="https://github.com/fabriciolelis/formula-insights-api" \
      org.opencontainers.image.description="Formula Insights API and season importer" \
      org.opencontainers.image.licenses="Apache-2.0"

# shortcut: patches packages ahead of the base image; remove each one once
# python:3.12-slim ships the fixed version or newer:
# - libzstd1 1.5.7+dfsg-1+deb13u1 (CVE-2026-124851)
# - libc6 and libc-bin 2.41-12+deb13u6 (CVE-2026-136270)
# - login.defs and passwd 1:4.17.5-0+deb13u1 (CVE-2026-150246)
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade \
        libzstd1 libc6 libc-bin login.defs passwd \
    && rm -rf /var/lib/apt/lists/*

# Least privilege: the API, the importer, and migrations never run as root.
# Kubernetes sets the same numeric UID and GID with runAsNonRoot.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app app

WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY app ./app
# Migrations ship in the image; a separate step runs `alembic upgrade head` (ADR-007).
COPY alembic.ini ./
COPY migrations ./migrations
ENV PATH="/app/.venv/bin:$PATH"

USER 10001:10001

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
