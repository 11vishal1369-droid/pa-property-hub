# syntax=docker/dockerfile:1
# Build context: repository root.
# Targets: "frontend" (website + admin panel static server), "backend" (FastAPI /api, incl. website content /api/webcontent).
# Host Nginx (aaPanel) proxies to these containers; there is no Nginx container.

FROM node:20-bookworm-slim AS frontend-build
WORKDIR /src/frontend
# Admin panel API calls go to the admin subdomain (same origin as the panel).
ARG REACT_APP_BACKEND_URL=https://admin.propertysavailable.com
# Firebase web config for the account-deletion OTP pages (public values from Firebase console > Project settings > Your apps)
ARG REACT_APP_FIREBASE_API_KEY
ARG REACT_APP_FIREBASE_AUTH_DOMAIN=new-accounting-b2d50.firebaseapp.com
ARG REACT_APP_FIREBASE_PROJECT_ID=new-accounting-b2d50
ARG REACT_APP_FIREBASE_APP_ID
ENV REACT_APP_BACKEND_URL=${REACT_APP_BACKEND_URL} \
    REACT_APP_FIREBASE_API_KEY=${REACT_APP_FIREBASE_API_KEY} \
    REACT_APP_FIREBASE_AUTH_DOMAIN=${REACT_APP_FIREBASE_AUTH_DOMAIN} \
    REACT_APP_FIREBASE_PROJECT_ID=${REACT_APP_FIREBASE_PROJECT_ID} \
    REACT_APP_FIREBASE_APP_ID=${REACT_APP_FIREBASE_APP_ID} \
    GENERATE_SOURCEMAP=false \
    CI=false
COPY frontend/package.json frontend/yarn.lock ./
RUN yarn install --frozen-lockfile --network-timeout 600000
COPY frontend/ ./
RUN rm -f .env src/setupProxy.js && yarn build

FROM node:20-alpine AS frontend
RUN npm install -g serve@14.2.4 && adduser -S -u 10001 app
WORKDIR /srv
COPY --from=frontend-build /src/frontend/build ./build
COPY deploy/serve/website.json ./website.json
COPY deploy/serve/admin.json ./admin.json
USER app
EXPOSE 3000 3001
# Command (port + config) is set per service in docker-compose.yml.

FROM python:3.11-slim AS python-base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY deploy/requirements.prod.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && useradd --system --uid 10001 app

FROM python-base AS backend
WORKDIR /app/backend
COPY backend/*.py backend/webcontent_default.json ./
RUN chown -R app /app
USER app
EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8001/api/')" || exit 1
# Single worker on purpose: audit-log hash chain uses an in-process lock.
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
