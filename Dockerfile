# Image of the hosted application (ADR-0039). Built, tested and published by
# .github/workflows/image.yml; fruehlux runs it. The base image is pinned by
# digest; Dependabot keeps it current. Runs as non-root on a read-only root
# file system and contains no keys and no records: everything arrives as
# environment variables at runtime (klarflux.hosted.serve).

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
ENV PATH=/app/.venv/bin:$PATH PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# The running application needs no package installer.
RUN python -m pip uninstall --yes --quiet --root-user-action=ignore pip
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY src/klarflux /app/src/klarflux
RUN python -m compileall -q /app/src
# The commit this image is built from, answered at /version.
ARG APP_COMMIT=unknown
ENV APP_COMMIT=$APP_COMMIT
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "--factory", "klarflux.hosted.serve:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
