# ── Stage 1: Builder ─────────────────────────────────────────────────────────
# Separate stage for any build-time work. Since we have zero pip dependencies,
# this stage is minimal — but the pattern is preserved so the Dockerfile scales
# cleanly if dependencies are added later without changing the production stage.
FROM python:3.11-slim AS builder

WORKDIR /build
COPY requirements.txt .

# Install dependencies into a local user directory so they can be cleanly
# copied to the production stage without bringing pip or build tools along.
RUN pip install --user --no-cache-dir -r requirements.txt


# ── Stage 2: Production ───────────────────────────────────────────────────────
# Final image contains only the runtime and application code.
# No pip, no build tools, no cache — minimises image size and attack surface.
FROM python:3.11-slim AS production

# Build-time arguments injected by Jenkins at docker build time.
# These become environment variables inside the running container,
# allowing /version to report exactly which commit is deployed.
ARG GIT_SHA=unknown
ARG APP_VERSION=0.0.0
ARG APP_ENV=production

ENV GIT_SHA=${GIT_SHA} \
    APP_VERSION=${APP_VERSION} \
    APP_ENV=${APP_ENV} \
    PORT=8080 \
    # Ensure Python output is not buffered — critical for structured log collection
    PYTHONUNBUFFERED=1 \
    # Prevent Python from writing .pyc files into the container filesystem
    PYTHONDONTWRITEBYTECODE=1

# Create a dedicated non-root user and group.
# Running as root inside a container is a security misconfiguration —
# it dramatically increases the blast radius of a container escape.
RUN groupadd --system appgroup && \
    useradd --system --gid appgroup --no-create-home appuser

WORKDIR /app

# Copy installed packages from builder stage
COPY --from=builder /root/.local /root/.local

# Copy application source
COPY app/ ./app/

# Transfer ownership to non-root user
RUN chown -R appuser:appgroup /app

# Switch to non-root user before the final CMD
USER appuser

EXPOSE 8080

# Liveness check: Kubernetes will restart the pod if this fails 3 times.
# Readiness check uses the same endpoint — pod only receives traffic when healthy.
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/health')" || exit 1

CMD ["python", "-m", "app.main"]