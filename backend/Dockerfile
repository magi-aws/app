FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/app/backend
COPY backend/pyproject.toml ./
COPY backend/iac_studio/ ./iac_studio/
RUN useradd --uid 10001 --create-home magi && mkdir /data && chown magi:magi /data
EXPOSE 8000 8002
CMD ["python", "-m", "iac_studio", "--host", "0.0.0.0", "--port", "8000", "--admin-port", "8002", "--api-only", "--db", "/data/app.sqlite"]

# The public RDS CA is provided by the release build, outside the source tree.
FROM runtime AS staging
ARG RDS_CA_SHA256
RUN --mount=type=secret,id=rds_ca,required=true \
    echo "$RDS_CA_SHA256  /run/secrets/rds_ca" | sha256sum --check - && \
    install -m 0444 /run/secrets/rds_ca /etc/ssl/certs/magi-rds.pem
RUN pip install --no-cache-dir '.[postgres,cognito,sagemaker]'
USER magi

FROM runtime AS local
RUN pip install --no-cache-dir '.[postgres,supabase,cognito,sagemaker,observability]'
USER magi
