FROM node:22-alpine AS build
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM nginx:stable-alpine
ARG NGINX_CONFIG=default.conf
ENV ADMIN_HOST=admin.localhost
COPY infra/nginx/${NGINX_CONFIG} /etc/nginx/templates/default.conf.template
COPY --from=build /build/dist /usr/share/nginx/html
COPY --from=build /build/dist-admin /usr/share/nginx/admin
EXPOSE 8080 8081
