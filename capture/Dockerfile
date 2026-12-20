FROM node:24-bookworm-slim AS ui
WORKDIR /build/dashboard
COPY dashboard/package*.json ./
RUN npm ci
COPY dashboard/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY mcp_capture/ ./mcp_capture/
COPY --from=ui /build/mcp_capture/static/ ./mcp_capture/static/
COPY checks/workflows.json ./workflows.json
RUN python -m pip install --no-cache-dir "uvicorn[standard]>=0.30" '.[postgres,insight,identity]' && useradd --system --uid 10001 em4
USER em4
ENTRYPOINT ["mcp-capture"]
