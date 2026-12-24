# syntax=docker/dockerfile:1

# ---- Stage 1: build ra file tĩnh ----
FROM --platform=$BUILDPLATFORM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY . .
RUN npm run build

# ---- Stage 2: nginx (non-root) phục vụ file tĩnh và chuyển /api sang service api ----
FROM nginxinc/nginx-unprivileged:mainline-alpine-slim AS runtime
# Image gốc thường chậm cập nhật bản vá của Alpine. CI luôn chạy lại stage này, không dùng cache.
USER root
RUN apk upgrade --no-cache
USER nginx
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/healthz"]
