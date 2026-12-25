FROM node:22-bookworm-slim AS frontend
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml action.yml LICENSE ./
COPY src ./src
COPY scripts ./scripts
COPY examples ./examples
RUN pip install --no-cache-dir '.[web]' && python scripts/bundle.py && useradd -u 10001 -m docdrift && mkdir -p /data && chown docdrift /data
COPY --from=frontend /web/dist ./web/dist
ENV DOCDRIFT_DATA=/data PORT=8766 PYTHONDONTWRITEBYTECODE=1
USER docdrift
EXPOSE 8766
CMD ["sh","-c","exec python -m uvicorn docdrift.api.main:create_app --factory --host 0.0.0.0 --port \"$PORT\" --no-access-log"]
