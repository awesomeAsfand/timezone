# syntax=docker/dockerfile:1
#
# One Dockerfile for local development and production, so the two cannot drift apart.
#   tailwind   - the standalone Tailwind CLI (no Node.js); builds the CSS, and is the
#                local "css" watcher service
#   dev        - local development (Django's dev server, test and lint tools)
#   e2e        - dev plus Playwright and a headless Chromium, for the browser tests
#   production - Gunicorn, built CSS and collected static files, non-root user

ARG PYTHON_VERSION=3.13
ARG TAILWIND_VERSION=4.3.5

# ---------------------------------------------------------------------------- tailwind
FROM debian:bookworm-slim AS tailwind
ARG TAILWIND_VERSION
ARG TARGETARCH
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
RUN set -eu; \
    case "${TARGETARCH:-amd64}" in \
      amd64) asset=tailwindcss-linux-x64 ;; \
      arm64) asset=tailwindcss-linux-arm64 ;; \
      *) echo "Unsupported architecture: ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    base="https://github.com/tailwindlabs/tailwindcss/releases/download/v${TAILWIND_VERSION}"; \
    cd /tmp; \
    curl -fsSLO "${base}/${asset}"; \
    curl -fsSL "${base}/sha256sums.txt" | grep "  \./${asset}\$" | sha256sum -c -; \
    install -m 0755 "${asset}" /usr/local/bin/tailwindcss; \
    rm "${asset}"
WORKDIR /app
COPY assets ./assets
COPY templates ./templates
COPY static ./static
RUN tailwindcss --input assets/css/site.css --output static/css/site.css --minify

# ------------------------------------------------------------------------- python base
FROM python:${PYTHON_VERSION}-slim AS python-base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PYTHONTZPATH=
# An empty PYTHONTZPATH makes zoneinfo read the tzdata package pinned in
# requirements/base.txt, not the operating system's zone files, whose version drifts.

FROM python-base AS builder
RUN python -m venv /opt/venv
COPY requirements/base.txt /tmp/requirements/base.txt
RUN pip install -r /tmp/requirements/base.txt

FROM builder AS builder-dev
COPY requirements/dev.txt /tmp/requirements/dev.txt
RUN pip install -r /tmp/requirements/dev.txt

FROM builder-dev AS builder-e2e
COPY requirements/e2e.txt /tmp/requirements/e2e.txt
RUN pip install -r /tmp/requirements/e2e.txt

FROM python-base AS runtime-base
RUN groupadd --system app \
 && useradd --system --gid app --home-dir /app --shell /usr/sbin/nologin app \
 && mkdir -p /app /downloads \
 && chown app:app /app /downloads
WORKDIR /app
# Where data importers cache their downloads (a named volume in Compose). Tool caches go
# to /tmp, because the home folder /app is the bind-mounted project folder locally.
ENV DOWNLOAD_DIR=/downloads \
    XDG_CACHE_HOME=/tmp/.cache
EXPOSE 8000

# --------------------------------------------------------------------------------- dev
FROM runtime-base AS dev
COPY --from=builder-dev /opt/venv /opt/venv
COPY --chown=app:app . .
USER app
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]

# --------------------------------------------------------------------------------- e2e
FROM runtime-base AS e2e
COPY --from=builder-e2e /opt/venv /opt/venv
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
# Playwright's bundled Node.js needs libatomic1 before it can install anything else.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 \
 && playwright install --with-deps --only-shell chromium \
 && chmod -R a+rX /ms-playwright \
 && rm -rf /var/lib/apt/lists/*
COPY --chown=app:app . .
COPY --from=tailwind --chown=app:app /app/static/css/site.css ./static/css/site.css
USER app
CMD ["pytest", "e2e"]

# -------------------------------------------------------------------------- production
FROM runtime-base AS production
COPY --from=builder /opt/venv /opt/venv
COPY --chown=app:app . .
COPY --from=tailwind --chown=app:app /app/static/css/site.css ./static/css/site.css
USER app
# Static files are collected into the image at build time, so every container started
# from one image serves exactly the same files. The values below exist only for this step.
RUN DJANGO_SETTINGS_MODULE=config.settings.production \
    DJANGO_SECRET_KEY=collectstatic-only \
    DJANGO_ALLOWED_HOSTS=localhost \
    DATABASE_URL=postgres://unused@localhost/unused \
    REDIS_URL=redis://localhost:6379/0 \
    python manage.py collectstatic --noinput
ENV DJANGO_SETTINGS_MODULE=config.settings.production
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz/', timeout=4).status == 200 else 1)"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--access-logfile", "-", "--forwarded-allow-ips", "*"]
