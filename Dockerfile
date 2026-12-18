FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend /app/backend
COPY frontend/dist /app/frontend/dist
RUN groupadd --system pipewatch && useradd --system --gid pipewatch pipewatch && mkdir -p /app/data && chown pipewatch:pipewatch /app/data
USER pipewatch
ENV PIPEWATCH_DB=/app/data/pipewatch.sqlite3
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn backend.main:app --host 0.0.0.0 --port \"${PORT:-8000}\""]
