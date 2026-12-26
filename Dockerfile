FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FACE_MATRIX_ENV=production \
    FACE_MATRIX_DATA_DIR=/data \
    HOST=0.0.0.0 \
    PORT=8000

WORKDIR /app

# Install runtime dependencies (opencv-python-headless avoids X11/GUI libs)
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

# Copy application source, static frontend, and pretrained ONNX models
COPY backend/ ./backend/
COPY frontend/ ./frontend/
COPY models/ ./models/
COPY run.py ./run.py

# Persistent SQLite volume mount point
RUN mkdir -p /data && useradd -m -u 1000 appuser && chown -R appuser:appuser /app /data
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os,urllib.request; p=os.getenv('PORT','8000'); r=urllib.request.urlopen(f'http://127.0.0.1:{p}/api/health',timeout=4); assert r.status==200" || exit 1

CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
