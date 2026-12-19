# syntax=docker/dockerfile:1.7
# EnterpriseOS Frontend — Multi-stage Production Dockerfile (Node 22 + Unprivileged Nginx)
# Digest pinning: in CI/CD production builds, override NODE_IMAGE and NGINX_IMAGE with
# immutable @sha256:... digests.

ARG NODE_IMAGE=node:22-alpine@sha256:83d923b3c7447fd998cbada9d918d67f64efc7375a104f4ce681f0e8cd496400
ARG NGINX_IMAGE=nginxinc/nginx-unprivileged:1.27-alpine@sha256:65e3e85dbaed8ba248841d9d58a899b6197106c23cb0ff1a132b7bfe0547e4c0

# -----------------------------------------------------------------------------
# Stage 1: Static bundle builder
# -----------------------------------------------------------------------------
FROM ${NODE_IMAGE} AS builder

# Public non-secret API path prefix only.
ARG VITE_API_BASE_URL=/api/v1
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

WORKDIR /build

COPY package.json package-lock.json ./
RUN npm ci

COPY index.html tsconfig.json vite.config.ts tailwind.config.ts postcss.config.js ./
COPY src ./src

RUN npm run build

# -----------------------------------------------------------------------------
# Stage 2: Minimal unprivileged Nginx runtime
# -----------------------------------------------------------------------------
FROM ${NGINX_IMAGE} AS runtime

COPY --chown=root:root nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder --chown=root:root /build/dist /usr/share/nginx/html

USER 101:101

EXPOSE 8080
STOPSIGNAL SIGQUIT

CMD ["nginx", "-g", "daemon off;"]
