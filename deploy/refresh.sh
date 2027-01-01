#!/usr/bin/env bash
# 每日刷新：采集 → 导出 → 分析 → 发布 → 备份
# 由 systemd 调用；也可手工执行（sudo -u aijd ./deploy/refresh.sh）
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/ai-jd-collection}"
PUBLISH_DIR=${PUBLISH_DIR:-/var/www/aijd}
AMEGOU_DIR=${AMEGOU_DIR:-/opt/amegou.com}
PY="${APP_DIR}/.venv/bin/python"
if [[ ! -x "$PY" ]]; then PY="$(command -v python3)"; fi

cd "$APP_DIR"
export PYTHONIOENCODING=utf-8

echo "=== $(date -Is) refresh start ==="

# 只有明确的部分成功才可继续。异常退出或全部失败不覆盖已发布站点。
result=0
"$PY" -m pipeline.collect || result=$?
if [[ "$result" != 0 && "$result" != 10 ]]; then
  echo "ALERT collect failed ($result), keeping previous site" >&2
  exit "$result"
fi

# 2) 导出前端数据
"$PY" -m pipeline.export

# 3) 分析（无 key 时自动降级为规则统计）
"$PY" -m pipeline.analyze --days 7 || echo "!! analyze 失败，跳过"

# 4) 发布：静态文件同步到 Caddy 目录（--delete 保证旧文件不残留）
#    设计系统（assets/）由 amegou.com 仓库提供，部署时同步过来；本地开发由 make assets 负责
if [[ -d "$AMEGOU_DIR/assets" ]]; then
  rsync -a --delete "$AMEGOU_DIR/assets/" "$APP_DIR/web/assets/"
fi
[[ -d "$PUBLISH_DIR" ]] || { echo "ALERT missing publish directory" >&2; exit 1; }
rsync -a --delete --exclude '.git' "$APP_DIR/web/" "$PUBLISH_DIR/"

# 5) 备份 SQLite（first_seen 历史是唯一不可再生数据）
umask 077
mkdir -p "$APP_DIR/backups"
backup="$APP_DIR/backups/jd-$(date +%F).sqlite3"
tmp="$(mktemp "$APP_DIR/backups/.jd-XXXXXXXX")"
trap 'rm -f -- "$tmp"' EXIT
sqlite3 "$APP_DIR/data/jd.sqlite3" ".backup '$tmp'"
[[ "$(sqlite3 -readonly "$tmp" 'PRAGMA quick_check;')" == ok ]] || { echo "ALERT backup failed" >&2; exit 1; }
mv -f -- "$tmp" "$backup"
find "$APP_DIR/backups" -name 'jd-*.sqlite3' -mtime +30 -delete

echo "=== $(date -Is) refresh done (status=$result) ==="
exit "$result"
