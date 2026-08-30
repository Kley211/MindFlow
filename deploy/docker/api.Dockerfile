FROM python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
WORKDIR /app
ENV PIP_DEFAULT_TIMEOUT=300 PIP_RETRIES=10
COPY apps/api/requirements.txt .
RUN pip install --no-cache-dir --timeout 300 --retries 10 --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt
COPY apps /app/apps
COPY alembic.ini /app/alembic.ini
COPY migrations /app/migrations
CMD ["uvicorn", "apps.api.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
