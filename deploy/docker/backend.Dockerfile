FROM python:3.11-slim

ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN python -m pip install --upgrade pip \
    && python -m pip install --index-url "${PIP_INDEX_URL}" -r /app/requirements.txt

COPY src /app/src
COPY rules /app/rules
COPY templates /app/templates
COPY deploy/docker/seed_minio.py /app/deploy/seed_minio.py

RUN mkdir -p /app/uploads /app/outputs /app/project_data

EXPOSE 8765

CMD ["python", "-m", "uvicorn", "src.server:app", "--host", "0.0.0.0", "--port", "8765"]
