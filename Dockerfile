FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY config ./config
COPY pdc_main.py .

ENV DB_URL=sqlite:////data/pdc_web.db \
    VECTOR_STORE_DIR=/data/vector_store \
    DATA_DIR=/data/data \
    DLP_RULES_PATH=/app/config/dlp_rules.json

EXPOSE 8000
CMD ["uvicorn", "app.web.main:app", "--host", "0.0.0.0", "--port", "8000"]
