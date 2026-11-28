FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

RUN pip install --no-cache-dir fastapi "uvicorn[standard]" requests

COPY src/netbox_core /app/src/netbox_core
COPY src/freshservice_sync /app/src/freshservice_sync
COPY src/freshservice_bridge /app/src/freshservice_bridge

EXPOSE 8081

CMD ["uvicorn", "freshservice_bridge.app:app", "--host", "0.0.0.0", "--port", "8081"]
