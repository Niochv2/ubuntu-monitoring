FROM python:3.11-slim

WORKDIR /app

# Layer 1: install dependencies first to leverage Docker build cache.
# This layer is only rebuilt when requirements.txt changes.
COPY exporter/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Layer 2: application code (changes more often than dependencies)
COPY exporter/ ./exporter/

# Non-root user for security best practices.
# group_add in docker-compose resolves the host docker group GID at runtime,
# which grants read access to /var/run/docker.sock without hardcoding GID 999.
RUN groupadd -g 999 dockerhost \
    && useradd -r -u 1001 -g dockerhost -d /app -s /sbin/nologin appuser \
    && chown -R appuser:dockerhost /app

USER appuser

EXPOSE 8000

# Run as a module so relative imports inside the exporter package resolve correctly
CMD ["python", "-m", "exporter.app"]
