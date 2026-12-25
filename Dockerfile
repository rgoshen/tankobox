# syntax=docker/dockerfile:1

# The base images are named by digest, so that a build is repeatable. Raise a version and its
# digest together.

# The web app is the same for every processor, so it is built on the builder's own.
FROM --platform=$BUILDPLATFORM node:24.23.0-trixie-slim@sha256:83079001d4ca6bf276035aa1c7b819b9542fc87a858a4fdc52ccc014bbf92143 AS web
# As pinned by packageManager in web/package.json.
RUN npm install --global pnpm@12.30.1
WORKDIR /web
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
RUN --mount=type=cache,target=/pnpm-store \
    pnpm install --frozen-lockfile --store-dir /pnpm-store
COPY web/ ./
RUN pnpm build

FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

FROM python:3.14-slim-trixie@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76 AS python

FROM python AS environment
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=0 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
# The dependencies first, so that a change to our code does not install them again.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable --no-install-project
COPY README.md LICENSE ./
COPY src/ src/
COPY migrations/ migrations/
# Installed into the environment with its migrations, so that no source is needed later.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

FROM python AS image
# The version in pyproject.toml, which a test holds this to: a plain `docker build` passes no
# arguments.
ARG VERSION=0.1.0
ARG REVISION=unknown
LABEL org.opencontainers.image.title="Tankobox" \
      org.opencontainers.image.description="Self-hosted web app for organizing and reading comics and manga" \
      org.opencontainers.image.source="https://github.com/rgoshen/tankobox" \
      org.opencontainers.image.licenses="AGPL-3.0-only" \
      org.opencontainers.image.version="$VERSION" \
      org.opencontainers.image.revision="$REVISION"
# tini is the first process, unar unpacks RAR, and djxl and jxlinfo (libjxl-tools) read JPEG XL.
# setpriv and prlimit are already in the base image.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends tini unar libjxl-tools \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir /config
COPY --from=environment /app/.venv /app/.venv
COPY --from=web /web/dist /app/web
COPY --chmod=0755 entrypoint.sh /usr/local/bin/entrypoint.sh
# HOME: unar wants a home folder it can use, and the user PUID names has none. With a read-only
# image, /tmp is the one place left to write.
ENV PATH="/app/.venv/bin:$PATH" \
    TANKOBOX_WEB_DIR=/app/web \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp
WORKDIR /app
EXPOSE 8080
# A failure in the first five minutes leaves it "starting" rather than "unhealthy", as upgrading
# the database of a large collection takes a while.
HEALTHCHECK --interval=30s --timeout=10s --start-period=5m --start-interval=2s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('TANKOBOX_PORT') or 8080}/api/health\", timeout=5)"]
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["tankobox", "serve"]
