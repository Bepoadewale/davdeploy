FROM python:3.12-slim

WORKDIR /app
RUN addgroup --system app && adduser --system --ingroup app app
COPY --from=ghcr.io/astral-sh/uv:0.9.15@sha256:4c1ad814fe658851f50ff95ecd6948673fffddb0d7994bdb019dcb58227abd52 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
# Install runtime dependencies only from uv.lock, hash-checked, then the app without resolving again.
RUN uv export --locked --no-emit-project --format requirements-txt --output-file /tmp/requirements.txt \
    && pip install --no-cache-dir --require-hashes --requirement /tmp/requirements.txt \
    && rm /tmp/requirements.txt /usr/local/bin/uv
COPY apps/api/src ./apps/api/src
RUN pip install --no-cache-dir --no-deps .
USER app
EXPOSE 8080 8090
CMD ["uvicorn", "davdeploy.main:app", "--host", "0.0.0.0", "--port", "8080"]
