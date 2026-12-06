FROM python:3.12-slim

ARG RELEASE_SHA=local
LABEL org.opencontainers.image.revision=$RELEASE_SHA
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ELIO_RELEASE_SHA=$RELEASE_SHA

WORKDIR /app
COPY requirements.lock.txt .
RUN pip install --no-cache-dir -r requirements.lock.txt && pip check \
    && groupadd --gid 10001 elio \
    && useradd --uid 10001 --gid 10001 --no-create-home elio \
    && install -d -o elio -g elio -m 0700 /var/lib/elio/private /var/lib/elio/credential-outbox
COPY app/ ./app/
COPY scripts/*.py ./scripts/
COPY sql/migrations/ ./sql/migrations/

USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health/ready', timeout=3).close()"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
