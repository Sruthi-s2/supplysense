# Stage 1: build the React app into plain files (HTML, JavaScript, CSS).
# Debian-based Node (glibc): TypeScript 7 ships native binaries built for glibc, not Alpine's musl.
FROM node:22-slim AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci
COPY index.html tsconfig.json vite.config.ts ./
COPY src/ src/
RUN npm run build

# Stage 2: serve only those files. Node and the source code are not in the final image.
# Official non-root nginx: runs as user 101 and listens on 8080 (ports below 1024 need root).
# Root only while building (copy + chmod), then back to user 101, so the running container is never root.
FROM nginxinc/nginx-unprivileged:1.28-alpine
USER root
# --chmod=644: readable by everyone. COPY keeps the file's permissions from the Mac, and an owner-only
# file there would be unreadable for user 101 here (nginx then stops with "Permission denied").
COPY --chmod=644 nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
RUN chmod -R a+rX /usr/share/nginx/html
USER 101
EXPOSE 8080
