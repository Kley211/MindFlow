FROM python:3.12-slim
WORKDIR /app
COPY apps/api/requirements.txt /tmp/api-requirements.txt
RUN pip install --no-cache-dir -r /tmp/api-requirements.txt
COPY apps /app/apps
CMD ["python", "-m", "apps.worker.app.main"]

