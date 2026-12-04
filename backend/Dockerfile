FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/app/backend
COPY backend/pyproject.toml ./
COPY backend/iac_studio/ ./iac_studio/
RUN pip install --no-cache-dir '.[postgres,supabase,observability]'
RUN useradd --uid 10001 --create-home magi && mkdir /data && chown magi:magi /data
USER magi
EXPOSE 8000
CMD ["python", "-m", "iac_studio", "--host", "0.0.0.0", "--port", "8000", "--api-only", "--db", "/data/app.sqlite"]
