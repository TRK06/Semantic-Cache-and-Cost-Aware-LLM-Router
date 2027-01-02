# Production image for the dashboard: build static files with Node, serve them with unprivileged nginx.
# Vite inlines VITE_* values at build time, so pass them as build arguments:
#   docker build --build-arg VITE_API_BASE_URL=https://api.example.com -t scr-dashboard .
FROM node:22-alpine AS build
WORKDIR /dashboard
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG VITE_API_BASE_URL=http://localhost:8000
ARG VITE_TENANT_ID=default
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL VITE_TENANT_ID=$VITE_TENANT_ID
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /dashboard/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD wget -qO- http://127.0.0.1:8080/healthz || exit 1
