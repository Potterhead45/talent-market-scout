FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12.10-slim-bookworm
WORKDIR /srv/scout
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY app/ ./app/
COPY scripts/serve_render.py ./scripts/serve_render.py
COPY --from=frontend-build /build/frontend/dist ./frontend/dist/
USER 10001:10001
CMD ["python", "-m", "scripts.serve_render"]
