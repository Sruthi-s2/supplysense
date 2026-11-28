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
FROM nginx:1.28-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
RUN chmod -R a+rX /usr/share/nginx/html
EXPOSE 80
