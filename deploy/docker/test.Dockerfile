FROM python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
WORKDIR /app
ENV PIP_DEFAULT_TIMEOUT=300 PIP_RETRIES=10
COPY apps/api/requirements.txt /app/apps/api/requirements.txt
COPY requirements-dev.txt /app/requirements-dev.txt
RUN pip install --no-cache-dir --timeout 300 --retries 10 --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-dev.txt
COPY apps /app/apps
COPY tests /app/tests
COPY scripts /app/scripts
COPY evaluation /app/evaluation
COPY alembic.ini /app/alembic.ini
COPY migrations /app/migrations
CMD ["python", "-m", "pytest", "-q", "tests/phase1"]
