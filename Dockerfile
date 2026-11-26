# syntax=docker/dockerfile:1
# Build locally. Third-party packages retain their own licences in the image.
ARG NODE_IMAGE=node:22-bookworm-slim@sha256:e9f565d32859f0cbfb52125eafe8be39390f24dac302dc3cdf566e8ba3ab21ee
ARG PYTHON_IMAGE=python:3.13-slim-bookworm@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72
FROM ${NODE_IMAGE} AS web
WORKDIR /build
COPY Harness/studio/package*.json ./
RUN npm ci
COPY Harness/studio/ ./
RUN npm run build

FROM ${PYTHON_IMAGE}
ARG CAD_VERSION=0.11.9
ARG UV_VERSION=0.10.7
ARG CADQUERY_VERSION=2.6.1
ARG BPY_VERSION=5.2.3
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 \
    UV_PYTHON_INSTALL_DIR=/opt/python UV_LINK_MODE=copy \
    DO_NOT_TRACK=1 CAD_TELEMETRY=0 CAD_UPDATE_CHECK=0 CAD_VIEWER_WARM=0 \
    CAD_ENGINE_WORKERS=2 CAD_ENGINE_WORKER_RSS_MB=4096 \
    PRINTLAB_ROOT=/data/printlab/workspace \
    PRINTLAB_CAD_PYTHON=/opt/cadquery-venv/bin/python \
    PRINTLAB_STUDIO_URL=https://printlab.home.wt \
    PRINTLAB_BAMBUDDY_URL=http://bambuddy:8000 \
    PRINTLAB_BAMBUDDY_PUBLIC_URL="" \
    CAD_STATE_DIR=/data/printlab/workspace/Runtime/cad \
    CAD_CACHE_DIR=/data/printlab/cache/cad \
    CAD_LAUNCHER_DIR=/data/printlab/workspace/Runtime/bin \
    CAD_ENGINE_DIR=/data/printlab/cache/cad/engine \
    CAD_ENGINE_PORT=3245 \
    UV_CACHE_DIR=/data/printlab/cache/uv \
    HOME=/data/printlab/workspace/Runtime/home \
    TMPDIR=/data/printlab/cache/tmp \
    PYTHONPATH=/opt/printlab/Harness \
    PATH=/opt/printlab-venv/bin:/opt/cad-venv/bin:/usr/local/bin:/usr/bin:/bin
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates git tini xvfb xauth libgl1 libegl1 libglib2.0-0 \
      libx11-6 libxext6 libxi6 libxrender1 libxfixes3 libxkbcommon0 \
      libsm6 libice6 libgomp1 libfontconfig1 libfreetype6 libdbus-1-3 \
      libxrandr2 libxcursor1 libxinerama1 libxxf86vm1 libxss1 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir "uv==${UV_VERSION}"
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY --from=web /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
WORKDIR /opt/printlab
COPY scripts/requirements.lock /tmp/printlab-requirements.lock
RUN UV_CACHE_DIR=/tmp/uv-cache uv venv --python /usr/local/bin/python /opt/printlab-venv \
    && UV_CACHE_DIR=/tmp/uv-cache uv pip install --python /opt/printlab-venv/bin/python --require-hashes -r /tmp/printlab-requirements.lock \
    && rm -rf /tmp/uv-cache
RUN UV_CACHE_DIR=/tmp/uv-cache uv python install 3.14 \
    && UV_CACHE_DIR=/tmp/uv-cache uv venv --python 3.14 /opt/cad-venv \
    && UV_CACHE_DIR=/tmp/uv-cache uv pip install --python /opt/cad-venv/bin/python \
         "cad-server==${CAD_VERSION}" "cad-mcp==${CAD_VERSION}" "cad[build123d,kicad]==${CAD_VERSION}" \
    && rm -rf /tmp/uv-cache
RUN UV_CACHE_DIR=/tmp/uv-cache uv venv --python /usr/local/bin/python /opt/cadquery-venv \
    && UV_CACHE_DIR=/tmp/uv-cache uv pip install --python /opt/cadquery-venv/bin/python \
         "cadquery==${CADQUERY_VERSION}" "trimesh==4.11.1" \
    && UV_CACHE_DIR=/tmp/uv-cache uv venv --python /usr/local/bin/python /opt/blender-venv \
    && UV_CACHE_DIR=/tmp/uv-cache uv pip install --python /opt/blender-venv/bin/python "bpy==${BPY_VERSION}" \
    && rm -rf /tmp/uv-cache
COPY scripts/inspector-dependencies/ /opt/bambu-inspector/
RUN npm ci --prefix /opt/bambu-inspector && npm cache clean --force
COPY . /opt/printlab/
RUN python /opt/printlab/scripts/extend_a2l_inspector.py /opt/bambu-inspector
COPY --from=web /build/dist /opt/printlab/Harness/studio/dist
RUN UV_CACHE_DIR=/tmp/uv-cache uv pip install --python /opt/printlab-venv/bin/python --no-deps /opt/printlab/Harness \
    && rm -rf /tmp/uv-cache \
    && ln -s /opt/printlab/deploy/linux/blender /usr/local/bin/blender \
    && /usr/sbin/groupadd -g 1000 printlab && /usr/sbin/useradd -u 1000 -g 1000 -M -d /home/printlab printlab \
    && chmod +x /opt/printlab/deploy/linux/blender \
    && mkdir -p /opt/printlab/Runtime/third-party \
    && ln -s /opt/printlab-venv /opt/printlab/Runtime/venv \
    && ln -s /opt/bambu-inspector /opt/printlab/Runtime/third-party/bambu-inspector
# Runtime integrations may need another Python minor version (bpy uses 3.13).
# Keep the image's CAD interpreter in /opt/python immutable; downloaded runtimes
# belong to the writable, rebuildable cache owned by the application user.
ENV UV_PYTHON_INSTALL_DIR=/data/printlab/cache/python
EXPOSE 8018 3245
USER 1000:1000
HEALTHCHECK --interval=30s --timeout=10s --start-period=90s --retries=3 \
  CMD ["python", "/opt/printlab/deploy/linux/healthcheck.py"]
ENTRYPOINT ["/usr/bin/tini", "--", "python", "/opt/printlab/deploy/linux/entrypoint.py"]
