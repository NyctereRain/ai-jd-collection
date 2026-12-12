#!/usr/bin/env bash
# 每日刷新：采集 → 导出 → 分析 → 发布 → 备份
# 由 systemd 调用；也可手工执行（sudo -u aijd ./deploy/refresh.sh）
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/ai-jd-collection}"
PUBLISH_DIR=${PUBLISH_DIR:-/var/www/ai-jd}
AMEGOU_DIR=${AMEGOU_DIR:-/opt/amegou.com}
PY="${APP_DIR}/.venv/bin/python"
if [[ ! -x "$PY" ]]; then PY="$(command -v python3)"; fi

cd "$APP_DIR"
export PYTHONIOENCODING=utf-8

echo "=== $(date -Is) refresh start ==="

# 1) 采集（失败不中断：部分源挂了也要出报表）
"$PY" -m pipeline.collect || echo "!! collect 部分失败，继续"

# 2) 导出前端数据
"$PY" -m pipeline.export

# 3) 分析（无 key 时自动降级为规则统计）
"$PY" -m pipeline.analyze --days 7 || echo "!! analyze 失败，跳过"

# 4) 发布：静态文件同步到 Caddy 目录（--delete 保证旧文件不残留）
#    设计系统（assets/）由 amegou.com 仓库提供，部署时同步过来；本地开发由 make assets 负责
if [[ -d "$AMEGOU_DIR/assets" ]]; then
  rsync -a --delete "$AMEGOU_DIR/assets/" "$APP_DIR/web/assets/"
fi
if [[ -d "$PUBLISH_DIR" ]]; then
  rsync -a --delete --exclude '.git' "$APP_DIR/web/" "$PUBLISH_DIR/"
fi

# 5) 备份 SQLite（first_seen 历史是唯一不可再生数据）
mkdir -p "$APP_DIR/backups"
sqlite3 "$APP_DIR/data/jd.sqlite3" ".backup '$APP_DIR/backups/jd-$(date +%F).sqlite3'"
find "$APP_DIR/backups" -name 'jd-*.sqlite3' -mtime +30 -delete

echo "=== $(date -Is) refresh done ==="
