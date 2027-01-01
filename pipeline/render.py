"""无头浏览器渲染兜底：用于官方接口被加密/纯前端渲染的站点（Moka 系）。

仅用于两家公司（DeepSeek / Kimi），低频调用；渲染结果落磁盘缓存，避免重复打开。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import config

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def browser_path() -> str:
    env = os.environ.get("AIJD_BROWSER")
    if env:
        if Path(env).is_file():
            return env
        raise RuntimeError("找不到 AIJD_BROWSER 指定的浏览器")
    for p in EDGE_CANDIDATES:
        if Path(p).exists():
            return p
    for name in ("google-chrome", "chromium", "chromium-browser"):
        if path := shutil.which(name):
            return path
    raise RuntimeError("找不到 Edge/Chrome，可设置环境变量 AIJD_BROWSER 指向浏览器可执行文件")


def dump_dom(url: str, wait_ms: int = 12000, height: int = 2600) -> str:
    """渲染页面并返回 DOM。失败抛异常。"""
    exe = browser_path()
    # Snap Chromium 无法访问宿主机私有 /tmp，使用服务用户主目录下的非隐藏目录。
    parent = None
    if os.name == "posix" and os.access(Path.home(), os.W_OK):
        parent = Path.home() / "aijd-browser"
        parent.mkdir(mode=0o700, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="aijd-prof-", dir=parent))
    try:
        cmd = [
            exe, "--headless=new", "--disable-gpu", "--disable-dev-shm-usage", "--no-first-run",
            "--no-default-browser-check", "--hide-scrollbars", "--disable-extensions",
            f"--window-size=1440,{height}", f"--virtual-time-budget={wait_ms}",
            f"--user-data-dir={profile}", "--dump-dom", url,
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=120)
        html = proc.stdout.decode("utf-8", "replace")
        if proc.returncode or len(html) < 2000:
            # 只在服务日志中输出诊断信息，公开的 meta.json 不包含 stderr。
            diagnostic = proc.stderr.decode("utf-8", "replace").strip()[-500:]
            print(f"[browser] exit={proc.returncode} bytes={len(proc.stdout)} {diagnostic}")
            raise RuntimeError(f"浏览器渲染异常，退出码 {proc.returncode}，输出 {len(proc.stdout)} 字节")
        return html
    finally:
        shutil.rmtree(profile, ignore_errors=True)


def cached_dump(url: str, slug: str, key: str, max_age_days: int = 1) -> str:
    """默认按 UTC 自然日更新，避免定时器的随机延迟跳过次日采集。"""
    cache_dir = config.DATA_DIR / "render_cache" / slug
    cache_dir.mkdir(parents=True, exist_ok=True)
    f = cache_dir / f"{key}.html"
    if f.exists() and 0 <= time.time() // 86400 - f.stat().st_mtime // 86400 < max_age_days:
        cached = f.read_text(encoding="utf-8", errors="replace")
        if len(cached) >= 2000:
            return cached
    html = dump_dom(url)
    f.write_text(html, encoding="utf-8")
    return html
