FROM node:22-alpine AS frontend
WORKDIR /build/frontend
ENV NODE_OPTIONS=--max-old-space-size=384
COPY app/frontend/package.json app/frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY app/frontend/ ./
RUN npm run build

# The public door: nginx serves the pages and forwards /api. The site config is mounted.
FROM nginx:stable-alpine AS web
COPY --from=frontend /build/frontend/dist /usr/share/nginx/html/
COPY --from=frontend /build/frontend/dist-admin /usr/share/nginx/admin/
EXPOSE 80

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
COPY multi-agent-system/ /opt/engine/
COPY app/backend/ /opt/app/backend/
RUN pip install --no-cache-dir -r /opt/engine/requirements-costs.txt /opt/engine '/opt/app/backend[postgres,mcp,supabase,cognito,observability]'
COPY --from=frontend /build/frontend/dist /opt/frontend/
COPY --from=frontend /build/frontend/dist-admin /opt/frontend-admin/
COPY app/scripts/ /opt/app/scripts/
RUN useradd --uid 10001 --create-home magi && mkdir -p /data && chown magi:magi /data
USER magi
WORKDIR /opt/app/backend
EXPOSE 8000 8002
CMD ["python", "-m", "iac_studio", "--host", "0.0.0.0", "--port", "8000", "--admin-port", "8002", "--db", "/data/app.sqlite", "--frontend", "/opt/frontend", "--admin-frontend", "/opt/frontend-admin"]
