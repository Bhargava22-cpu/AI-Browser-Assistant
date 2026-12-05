FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 AGENT_MODE=extension AGENT_DB_PATH=/app/data/agent.db GOOGLE_CREDENTIALS_DIR=/app/data/credentials
COPY pyproject.toml README.md ./
COPY backend ./backend
RUN pip install --no-cache-dir -e . && mkdir -p /app/data
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-access-log"]
