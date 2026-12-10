FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Tesseract OCR (English + Hindi) for the offline / low-cost fallback
RUN apt-get update     && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin     && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-dev.txt ./
RUN pip install -r requirements.txt -r requirements-dev.txt

COPY . .

EXPOSE 8000
# Migrate, (re)load the GST rate table, load the official GST documents for the assistant in the background (the first
# load waits out the AI's rate limit for a few minutes; later starts skip unchanged files), then serve on $PORT.
CMD ["sh", "-c", "alembic upgrade head && python -m app.seed.gst_rates --if-empty && { (python -m app.knowledge.ingest || echo 'GST documents not loaded; document search is unavailable') & } && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
