# GTA6 100% 全收集路网导航 —— 站点 + 进度云同步（Node，零依赖，非 root，监听 8080）
#   docker build -t gta6-100-nav .
#   docker run -d -p 8765:8080 -v gta6-nav-data:/data --name gta6-nav gta6-100-nav   →  http://localhost:8765/
# 同步的进度存在 /data（每个同步码一个 JSON 文件），挂载数据卷才能在重建容器后保留。
FROM node:22-alpine
LABEL org.opencontainers.image.title="gta6-100-nav" \
      org.opencontainers.image.description="GTA6 100% 全收集超清路网导航（非官方粉丝工具），支持多设备进度同步" \
      org.opencontainers.image.licenses="MIT"
WORKDIR /app
COPY server.js index.html manifest.webmanifest sync.js map-engine.js street_nav_grid.js road_graph.js \
     all_100_data.js all_100_rich.js gs_extra.js ./
COPY img ./img
RUN mkdir -p /data && chown node:node /data
ENV HOST=0.0.0.0 PORT=8080 NO_OPEN=1 DATA_DIR=/data NODE_ENV=production
VOLUME /data
USER node
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
CMD ["node", "server.js"]
