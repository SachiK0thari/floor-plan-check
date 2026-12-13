# The public, sample-only demo (plancheck/public_demo.py). It takes no uploads and needs
# no API key. The sample plans are checked while the image is built, so a rule change that
# breaks them stops the build and not the running service.
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY . .
ENV PATH="/app/.venv/bin:$PATH"
RUN python -m compileall -q plancheck \
    && python -m plancheck.public_demo prepare /app/samples

FROM python:3.13-slim
RUN useradd --system --no-create-home plancheck
WORKDIR /app
COPY --from=build /app /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 XDG_CACHE_HOME=/tmp
USER plancheck
EXPOSE 8080
# Cloud Run sets PORT. exec makes Python the main process, so it receives SIGTERM.
CMD ["sh", "-c", "exec python -m plancheck.public_demo serve /app/samples --host 0.0.0.0 --port ${PORT:-8080}"]
