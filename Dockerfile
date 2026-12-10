# 后台服务镜像
# 采集需要 Chromium（Moka 渲染），所以镜像里装了 chromium；
# 只想跑 API 的话可以去掉 chromium 那一行，镜像小 300MB。
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Shanghai

RUN apt-get update && apt-get install -y --no-install-recommends \
        chromium sqlite3 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pipeline/ ./pipeline/
COPY server/ ./server/
COPY deploy/ ./deploy/
COPY tools/ ./tools/

# 数据目录挂载点（SQLite、快照、日志）
RUN mkdir -p /app/data /app/site/data
VOLUME ["/app/data"]

ENV AIJD_BROWSER=/usr/bin/chromium
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/healthz || exit 1

CMD ["uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
