# Универсальная сборка не используется — см. Dockerfile.ingestion и Dockerfile.search
# ingestion:  docker build -f Dockerfile.ingestion -t fuzzy-ingestion .
# search:       docker build -f Dockerfile.search -t fuzzy-search .

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt
COPY service1_ingestion/main.py ./ingestion_main.py
COPY service1_ingestion/static ./static
COPY service1_ingestion/templates ./templates
ENV PYTHONUNBUFFERED=1
CMD ["uvicorn", "ingestion_main:app", "--host", "0.0.0.0", "--port", "8000"]
