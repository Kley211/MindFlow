FROM python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
WORKDIR /app
COPY apps/api/requirements.txt /tmp/api-requirements.txt
RUN pip install --no-cache-dir -r /tmp/api-requirements.txt
COPY apps /app/apps
COPY alembic.ini /app/alembic.ini
COPY migrations /app/migrations
CMD ["python", "-m", "apps.worker.app.main"]
