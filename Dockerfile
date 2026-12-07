FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1 AS geometry
WORKDIR /app/geometry
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libxrender1 libsm6 libgomp1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv==0.12.9
COPY geometry/pyproject.toml geometry/uv.lock ./
RUN uv sync --locked --no-dev --no-cache --python /usr/local/bin/python
COPY geometry/forgespec_geo ./forgespec_geo
ENV FORGESPEC_GEOMETRY_DATA=/data
RUN .venv/bin/python -m forgespec_geo.library build && mkdir /data && chown 1000:1000 /data
USER 1000:1000
CMD [".venv/bin/uvicorn", "forgespec_geo.server:app", "--host", "0.0.0.0", "--port", "8788"]

FROM node:24-bookworm-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f AS harness
WORKDIR /app/harness
COPY harness/package*.json ./
RUN npm ci --omit=dev --no-audit --no-fund && mkdir /data && chown node:node /data
COPY harness/src ./src
COPY contract /app/contract
ENV FORGESPEC_DATA_DIR=/data
USER node
CMD ["node", "src/main.ts"]

FROM node:24-bookworm-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f AS frontend-dev
WORKDIR /app/web
RUN npm install --global pnpm@12.0.0
COPY web/package.json web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
COPY contract /app/contract

FROM frontend-dev AS frontend
RUN pnpm build

FROM rust:1.97-bookworm@sha256:0e2bcaef56d041a486784e54104a81aebe0da44bd03019bd70bc0401e42e4a97 AS windows-build
RUN apt-get update && apt-get install -y --no-install-recommends gcc-mingw-w64-x86-64 nsis && rm -rf /var/lib/apt/lists/*
RUN rustup target add x86_64-pc-windows-gnu
WORKDIR /app/desktop
COPY desktop/ ./
COPY --from=frontend /app/web/dist /app/web/dist
RUN --mount=type=cache,id=forgespec-windows-cargo,target=/usr/local/cargo/registry \
    --mount=type=cache,id=forgespec-windows-target,target=/app/desktop/target \
    cargo build --jobs 1 --locked --release --target x86_64-pc-windows-gnu && \
    cd target/x86_64-pc-windows-gnu/release && cp build/webview2-com-sys-*/out/x64/WebView2Loader.dll . && cd ../../.. && \
    mkdir /out && makensis setup.nsi

FROM scratch AS windows-installer
COPY --from=windows-build /out/ /

FROM nginx:stable-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3 AS workbench
COPY deploy/workbench.conf /etc/nginx/conf.d/default.conf
COPY --from=frontend /app/web/dist /usr/share/nginx/html
