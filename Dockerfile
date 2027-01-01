# GTA6 100% 全收集路网导航 —— 纯静态站点镜像（nginx，非 root，监听 8080）
#   docker build -t gta6-100-nav .
#   docker run -d -p 8765:8080 --name gta6-nav gta6-100-nav   →  http://localhost:8765/

# ---- stage 1: collect the site files and pre-compress them ----
FROM alpine:3.20 AS build
WORKDIR /site
COPY index.html manifest.webmanifest map-engine.js street_nav_grid.js road_graph.js \
     all_100_data.js all_100_rich.js gs_extra.js ./
COPY img ./img
RUN set -eux; \
    find . -type f \( -name '*.html' -o -name '*.js' -o -name '*.webmanifest' \) -exec gzip -9 -k -n {} \; ; \
    ls -la

# ---- stage 2: runtime ----
FROM nginxinc/nginx-unprivileged:1.27-alpine
LABEL org.opencontainers.image.title="gta6-100-nav" \
      org.opencontainers.image.description="GTA6 100% 全收集超清路网导航（非官方粉丝工具，静态站点）" \
      org.opencontainers.image.licenses="MIT"
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /site /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
