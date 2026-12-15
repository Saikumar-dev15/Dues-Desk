FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 3000
# WEB_CONCURRENCY = number of worker processes (uvicorn reads it). User data lives in PostgreSQL, so more workers are safe
# for logged-in users; set AUTH_MODE=required when you use more than one (the logged-out demo keeps its data in one process).
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-3000} --proxy-headers --forwarded-allow-ips '*'"]
