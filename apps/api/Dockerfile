FROM python:3.10-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    ZDWIKI_KNOWLEDGE_DIR=/data/knowledge ZDWIKI_RAW_DIR=/data/knowledge/raw \
    ZDWIKI_DB_PATH=/data/index/zdwiki.db
COPY apps/api/requirements.lock.txt /app/requirements.lock.txt
RUN pip install --no-cache-dir -r requirements.lock.txt \
    && groupadd -g 10001 zdwiki && useradd -u 10001 -g zdwiki zdwiki \
    && mkdir -p /data/knowledge /data/index && chown -R zdwiki:zdwiki /data
# Segmentation uses bundled dictionaries; do not create/download a user corpus.
ENV PYTHAINLP_READ_ONLY=1 PYTHAINLP_OFFLINE=1
COPY apps/api/app /app/app
COPY schema /schema
COPY config /app/config
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=4)"
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers"]
