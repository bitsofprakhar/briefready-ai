# syntax=docker/dockerfile:1
# ---- Stage 1: build the React production bundle ----
FROM node:22-alpine AS build

WORKDIR /app

COPY package.json package-lock.json* ./
RUN npm ci --no-audit --no-fund

COPY . .
# Same-origin API calls in production (Caddy routes /api to the backend)
ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

# ---- Stage 2: serve static assets with Caddy ----
FROM caddy:2.8-alpine AS runtime

# Caddy serves the SPA and reverse-proxies /api to the backend container.
# The site configuration is mounted by docker-compose.yml from deployment/Caddyfile.
COPY --from=build /app/dist /srv

EXPOSE 80 443

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -qO- http://127.0.0.1:2019/config/ >/dev/null 2>&1 || exit 1

CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
