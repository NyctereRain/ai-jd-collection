# -*- coding: utf-8 -*-
"""无头浏览器渲染兜底：用于官方接口被加密/纯前端渲染的站点（Moka 系）。

仅用于两家公司（DeepSeek / Kimi），低频调用；渲染结果落磁盘缓存，避免重复打开。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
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
    if env and Path(env).exists():
        return env
    for p in EDGE_CANDIDATES:
        if Path(p).exists():
            return p
    raise RuntimeError("找不到 Edge/Chrome，可设置环境变量 AIJD_BROWSER 指向浏览器可执行文件")


def dump_dom(url: str, wait_ms: int = 12000, height: int = 2600) -> str:
    """渲染页面并返回 DOM。失败抛异常。"""
    exe = browser_path()
    profile = Path(tempfile.mkdtemp(prefix="aijd-prof-"))
    try:
        cmd = [
            exe, "--headless=new", "--disable-gpu", "--no-first-run",
            "--no-default-browser-check", "--hide-scrollbars", "--disable-extensions",
            f"--window-size=1440,{height}", f"--virtual-time-budget={wait_ms}",
            f"--user-data-dir={profile}", "--dump-dom", url,
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=120)
        html = proc.stdout.decode("utf-8", "replace")
        if len(html) < 2000:
            raise RuntimeError(f"渲染结果过短（{len(html)} 字节）：{url}")
        return html
    finally:
        shutil.rmtree(profile, ignore_errors=True)


def cached_dump(url: str, slug: str, key: str, max_age_days: int = 7) -> str:
    """列表页缓存：同一 slug 同一天只渲染一次。"""
    cache_dir = config.DATA_DIR / "render_cache" / slug
    cache_dir.mkdir(parents=True, exist_ok=True)
    f = cache_dir / f"{key}.html"
    if f.exists():
        return f.read_text(encoding="utf-8", errors="replace")
    html = dump_dom(url)
    f.write_text(html, encoding="utf-8")
    return html
