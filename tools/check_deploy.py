"""只读检查 VPS 的定时器、最近发布、采集来源和 SQLite 日备份。"""
import datetime as dt
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def backup_status(folder: Path, now: float) -> str:
    files = sorted(folder.glob("jd-????-??-??.sqlite3"))
    if not files:
        return "missing"
    latest = files[-1]
    if now - latest.stat().st_mtime > 26 * 3600:
        return "stale"
    with closing(sqlite3.connect(latest.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            return "corrupt"
        if not conn.execute("SELECT 1 FROM postings WHERE first_seen IS NOT NULL LIMIT 1").fetchone():
            return "empty"
    return "ok"


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    published = Path(os.environ.get("PUBLISH_DIR", "/var/www/aijd"))
    now = dt.datetime.now(dt.UTC).timestamp()
    errors = []
    for command in (["is-enabled", "aijd-refresh.timer"], ["is-active", "aijd-refresh.timer"],
                    ["is-active", "aijd-api.service"]):
        outcome = subprocess.run(["systemctl", *command], capture_output=True, text=True, timeout=10)
        print(*command, outcome.stdout.strip())
        if outcome.returncode:
            errors.append(command[-1])
    subprocess.run(["systemctl", "list-timers", "--no-pager", "aijd-refresh.timer"], timeout=10)
    for path, key in [(root / "data/last_run.json", "finished"), (published / "data/meta.json", "generated_at")]:
        try:
            data = json.loads(path.read_text(encoding="utf8"))
            age = (now - dt.datetime.fromisoformat(data[key]).timestamp()) / 3600
            sources = data.get("last_run", data)["sources"]
            failed = [s["slug"] for s in sources if not s["ok"]]
            print(path.name, f"age={age:.1f}h", f"sources={len(sources)}", "failed=", failed)
            if failed or not 0 <= age <= 26 or not sources:
                errors.append(path.name)
        except (OSError, ValueError, KeyError, TypeError):
            errors.append(path.name)
    try:
        status = backup_status(root / "backups", now)
    except (sqlite3.Error, OSError):
        status = "unreadable"
    print("backup", status)
    if status != "ok":
        errors.append("backup")
    if errors:
        print("ALERT", ", ".join(errors), file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
