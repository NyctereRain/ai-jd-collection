#!/usr/bin/env bash
# 一键安装：在 Ubuntu 22.04 / 24.04 上把 AI JD Collection 装成每天自动跑的服务
#
#   sudo AIJD_DOMAIN=aijd.example.com bash deploy/install.sh
#
# 前置：仓库已 clone 到 /opt/ai-jd-collection，DNS 已指向本机
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/ai-jd-collection}"
PUBLISH_DIR="${PUBLISH_DIR:-/var/www/ai-jd}"
SVC_USER="${SVC_USER:-aijd}"
DOMAIN="${AIJD_DOMAIN:-}"

log() { printf '\n\033[1;33m== %s\033[0m\n' "$*"; }

[[ $EUID -eq 0 ]] || { echo "请用 root 运行"; exit 1; }
[[ -d "$APP_DIR" ]] || { echo "找不到 $APP_DIR，请先 git clone"; exit 1; }

log "1/8 安装系统依赖"
apt-get update -qq
apt-get install -y -qq python3 python3-venv chromium sqlite3 rsync caddy >/dev/null

log "2/8 创建服务用户 $SVC_USER"
id -u "$SVC_USER" >/dev/null 2>&1 || useradd -r -m -s /bin/bash "$SVC_USER"
mkdir -p /var/log/aijd "$PUBLISH_DIR" "$APP_DIR/backups"
chown -R "$SVC_USER:$SVC_USER" "$APP_DIR" /var/log/aijd "$PUBLISH_DIR"

log "3/8 准备 Python 环境"
sudo -u "$SVC_USER" python3 -m venv "$APP_DIR/.venv"
sudo -u "$SVC_USER" "$APP_DIR/.venv/bin/pip" install --quiet --upgrade pip
sudo -u "$SVC_USER" "$APP_DIR/.venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt"

log "4/8 安装环境变量文件"
if [[ ! -f /etc/aijd.env ]]; then
  install -m 600 -o root -g root "$APP_DIR/deploy/aijd.env.example" /etc/aijd.env
  echo "  已生成 /etc/aijd.env —— 记得填入 AIJD_ADMIN_PASSWORD / AIJD_SECRET / DEEPSEEK_API_KEY"
fi

log "5/8 安装 systemd 服务（API 常驻 + 每日刷新）"
install -m 644 "$APP_DIR/deploy/aijd-api.service"     /etc/systemd/system/
install -m 644 "$APP_DIR/deploy/aijd-refresh.service" /etc/systemd/system/
install -m 644 "$APP_DIR/deploy/aijd-refresh.timer"   /etc/systemd/system/
chmod +x "$APP_DIR/deploy/refresh.sh"
systemctl daemon-reload
systemctl enable --now aijd-api.service
systemctl enable --now aijd-refresh.timer

log "6/8 配置 Caddy"
if [[ -n "$DOMAIN" ]]; then
  sed "s|{\$AIJD_DOMAIN}|$DOMAIN|; s|{\$AIJD_ROOT:/var/www/ai-jd}|$PUBLISH_DIR|" \
    "$APP_DIR/deploy/Caddyfile" > /etc/caddy/Caddyfile
  mkdir -p /var/log/caddy && chown caddy:caddy /var/log/caddy 2>/dev/null || true
  systemctl reload caddy 2>/dev/null || systemctl restart caddy
  echo "  站点：https://$DOMAIN"
else
  echo "  未提供 AIJD_DOMAIN，跳过 Caddy 配置（可稍后手改 /etc/caddy/Caddyfile）"
fi

log "7/8 首次运行（约 5–10 分钟，含 Moka 渲染）"
sudo -u "$SVC_USER" bash "$APP_DIR/deploy/refresh.sh" || true

log "8/8 状态检查"
systemctl --no-pager --lines=0 status aijd-api.service || true
curl -fsS http://127.0.0.1:8000/healthz && echo "  API 健康" || echo "  !! API 未响应，检查 /var/log/aijd/api.log"

cat <<EOF

完成。常用命令：

  systemctl status aijd-api                  # 后台服务状态
  systemctl list-timers aijd-refresh.timer   # 下次采集时间
  journalctl -u aijd-api -n 50               # 最近日志
  tail -f /var/log/aijd/refresh.log          # 采集日志
  systemctl start aijd-refresh               # 手动跑一次采集

EOF
