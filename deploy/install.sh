#!/usr/bin/env bash
# 一键安装：在 Ubuntu 22.04 / 24.04 上把 AI JD Collection 装成每天自动跑的服务
#
#   sudo AIJD_DOMAIN=amegou.com bash deploy/install.sh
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
apt-get install -y -qq python3 python3-venv sqlite3 rsync curl ca-certificates >/dev/null

# Caddy：优先用发行版仓库；装不上就回退官方 apt 源（Debian/Ubuntu 都适用）
if ! command -v caddy >/dev/null 2>&1; then
  apt-get install -y -qq caddy >/dev/null 2>&1 || {
    echo "  发行版仓库没有 caddy，改用官方源"
    apt-get install -y -qq debian-keyring debian-archive-keyring apt-transport-https >/dev/null
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
      | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
      > /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -qq
    apt-get install -y -qq caddy >/dev/null
  }
fi

# 无头浏览器：只有 Moka 系（DeepSeek / Kimi）需要。
# Ubuntu 24.04 的 chromium 是 snap 包装，可能起不来；因此装了也先探测，探测不到就留空，
# 采集照常运行（这两家的详情会缺失），之后再用 AIJD_BROWSER 指定。
if ! command -v chromium >/dev/null 2>&1 && ! command -v chromium-browser >/dev/null 2>&1 \
   && ! command -v google-chrome >/dev/null 2>&1; then
  apt-get install -y -qq chromium >/dev/null 2>&1 || \
    echo "  !! 未能通过 apt 安装 chromium（Ubuntu 24.04 需要 snap，或不支持），Moka 渲染将跳过"
fi

log "2/8 创建服务用户 $SVC_USER"
id -u "$SVC_USER" >/dev/null 2>&1 || useradd -r -m -s /bin/bash "$SVC_USER"
mkdir -p /var/log/aijd "$PUBLISH_DIR" "$APP_DIR/backups"
chown -R "$SVC_USER:$SVC_USER" "$APP_DIR" /var/log/aijd "$PUBLISH_DIR"

log "3/8 准备 Python 环境"
sudo -u "$SVC_USER" python3 -m venv "$APP_DIR/.venv"
sudo -u "$SVC_USER" "$APP_DIR/.venv/bin/pip" install --quiet --upgrade pip
sudo -u "$SVC_USER" "$APP_DIR/.venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt"

# 设计系统来自 amegou.com 仓库（主页/博客也部署在那边）；这里只同步一份供 /jd/ 使用
AMEGOU_DIR="${AMEGOU_DIR:-/opt/amegou.com}"
if [[ -d "$AMEGOU_DIR/assets" ]]; then
  rsync -a --delete "$AMEGOU_DIR/assets/" "$APP_DIR/web/assets/"
  echo "  已同步设计系统：$AMEGOU_DIR/assets → web/assets"
else
  echo "  !! 未找到 $AMEGOU_DIR/assets，/jd/ 会缺少样式（可后补：clone amegou.com 后重跑）"
fi

log "4/8 安装环境变量文件"
if [[ ! -f /etc/aijd.env ]]; then
  install -m 600 -o root -g root "$APP_DIR/deploy/aijd.env.example" /etc/aijd.env
  echo "  已生成 /etc/aijd.env —— 记得填入 AIJD_ADMIN_PASSWORD / AIJD_SECRET / DEEPSEEK_API_KEY"
fi

# 探测无头浏览器并写进 env（没探测到就留空：采集照跑，仅 Moka 详情缺失）
BROWSER=""
for c in /usr/bin/chromium /usr/bin/chromium-browser /usr/bin/google-chrome /snap/bin/chromium; do
  [[ -x "$c" ]] && { BROWSER="$c"; break; }
done
if [[ -n "$BROWSER" ]] && ! grep -q '^AIJD_BROWSER=' /etc/aijd.env; then
  echo "AIJD_BROWSER=$BROWSER" >> /etc/aijd.env
  echo "  无头浏览器：$BROWSER"
elif [[ -z "$BROWSER" ]]; then
  echo "  !! 未找到无头浏览器，DeepSeek/Kimi 的详情将缺失（可后补 AIJD_BROWSER）"
fi

log "5/8 安装 systemd 服务（API 常驻 + 每日刷新）"
install -m 644 "$APP_DIR/deploy/aijd-api.service"     /etc/systemd/system/
install -m 644 "$APP_DIR/deploy/aijd-refresh.service" /etc/systemd/system/
install -m 644 "$APP_DIR/deploy/aijd-refresh.timer"   /etc/systemd/system/
chmod +x "$APP_DIR/deploy/refresh.sh"
systemctl daemon-reload
systemctl enable --now aijd-api.service
systemctl enable --now aijd-refresh.timer

log "6/8 配置 Caddy（源站 + 控制台两个入口）"
ORIGIN_HOST="${AIJD_ORIGIN_HOST:-origin.${DOMAIN:-amegou.com}}"
ADMIN_HOST="${AIJD_ADMIN_HOST:-admin.${DOMAIN:-amegou.com}}"

# 补必需的密钥（幂等：已有值就跳过）
ensure_secret() {
  local key="$1"
  if ! grep -qE "^${key}=.+" /etc/aijd.env; then
    local val; val="$(openssl rand -hex 32)"
    sed -i "s|^${key}=.*|${key}=${val}|" /etc/aijd.env
    echo "  已生成 ${key}"
  fi
}
ensure_secret AIJD_SECRET
ensure_secret AIJD_ORIGIN_SECRET

# 主机名与静态根写回 env（Caddy 从这里读）
set_env_value() {
  local key="$1" val="$2"
  if grep -qE "^${key}=" /etc/aijd.env; then
    sed -i "s|^${key}=.*|${key}=${val}|" /etc/aijd.env
  else
    echo "${key}=${val}" >> /etc/aijd.env
  fi
}
set_env_value AIJD_ORIGIN_HOST "$ORIGIN_HOST"
set_env_value AIJD_ADMIN_HOST "$ADMIN_HOST"
set_env_value AIJD_ROOT "$PUBLISH_DIR"

install -m 644 "$APP_DIR/deploy/Caddyfile" /etc/caddy/Caddyfile
mkdir -p /var/log/caddy && chown caddy:caddy /var/log/caddy 2>/dev/null || true

# Caddy 需要读到 /etc/aijd.env 里的域名与密钥
mkdir -p /etc/systemd/system/caddy.service.d
cat > /etc/systemd/system/caddy.service.d/aijd-env.conf <<'EOF'
[Service]
EnvironmentFile=/etc/aijd.env
EOF
systemctl daemon-reload

# 校验通过再 reload，避免坏配置把站点打挂
if ( set -a; . /etc/aijd.env; set +a; caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile ) >/dev/null 2>&1; then
  systemctl reload caddy 2>/dev/null || systemctl restart caddy
  echo "  源站：https://$ORIGIN_HOST  （仅 /jd/ 与 /data/，需密钥）"
  echo "  控制台：https://$ADMIN_HOST  （白名单：$(grep '^AIJD_ADMIN_ALLOW=' /etc/aijd.env | cut -d= -f2)）"
else
  echo "  !! Caddyfile 校验失败，未 reload。检查 /etc/aijd.env 是否缺变量（AIJD_ORIGIN_HOST / AIJD_ADMIN_HOST / AIJD_ORIGIN_SECRET / AIJD_ADMIN_ALLOW）"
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
