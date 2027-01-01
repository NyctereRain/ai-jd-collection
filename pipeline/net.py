"""HTTP 层：国内直连 / 境外走代理，自动降级，限速与重试。"""
from __future__ import annotations

import gzip
import io
import json
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config

_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE

_lock = threading.Lock()
_last_hit: dict[str, float] = {}
_stats = {"requests": 0, "retries": 0, "failures": 0, "fallbacks": 0, "bytes": 0}


def stats() -> dict:
    with _lock:
        return dict(_stats)


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).netloc.lower()


def _should_direct(url: str) -> bool:
    h = _host(url)
    return any(h == d or h.endswith("." + d) for d in config.DIRECT_HOSTS)


def _opener(use_proxy: bool, *extra_handlers):
    handlers = [urllib.request.HTTPSHandler(context=_CTX), *extra_handlers]
    if use_proxy and config.PROXY_ENABLED:
        handlers.append(urllib.request.ProxyHandler({"http": config.PROXY, "https": config.PROXY}))
    else:
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers)


def _throttle(host: str) -> None:
    with _lock:
        wait = config.MIN_INTERVAL - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    with _lock:
        _last_hit[host] = time.time()


def request(url: str, *, method: str = "GET", data: bytes | None = None,
            headers: dict | None = None, timeout: int | None = None,
            retries: int | None = None) -> bytes:
    """返回原始响应体；失败抛最后一个异常。"""
    timeout = timeout or config.TIMEOUT
    retries = retries if retries is not None else config.RETRIES
    hdrs = {"User-Agent": config.USER_AGENT_WIN, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate"}
    hdrs.update(headers or {})
    host = _host(url)
    prefer_proxy = not _should_direct(url)

    last_err: Exception | None = None
    for attempt in range(retries):
        use_proxy = prefer_proxy
        if attempt >= 2 and prefer_proxy:
            use_proxy = False          # 连续失败后降级直连
        _throttle(host)
        req = urllib.request.Request(url, data=data, method=method)
        for k, v in hdrs.items():
            req.add_header(k, v)
        try:
            with _opener(use_proxy).open(req, timeout=timeout) as resp:
                body = resp.read()
                enc = (resp.headers.get("Content-Encoding") or "").lower()
                if enc == "gzip" or body[:2] == b"\x1f\x8b":
                    body = gzip.GzipFile(fileobj=io.BytesIO(body)).read()
                with _lock:
                    _stats["requests"] += 1
                    _stats["bytes"] += len(body)
                return body
        except Exception as e:                      # noqa: BLE001
            last_err = e
            with _lock:
                _stats["retries"] += 1
                if attempt >= 2 and prefer_proxy:
                    _stats["fallbacks"] += 1
            time.sleep(0.6 * (attempt + 1))
    with _lock:
        _stats["failures"] += 1
    raise RuntimeError(f"{method} {url} failed after {retries} tries: {last_err}")


def get_json(url: str, **kw):
    body = request(url, **kw)
    return json.loads(body.decode("utf-8", "replace"))


def post_json(url: str, payload, headers: dict | None = None, **kw):
    hdrs = {"Content-Type": "application/json"}
    hdrs.update(headers or {})
    body = request(url, method="POST", data=json.dumps(payload).encode("utf-8"),
                   headers=hdrs, **kw)
    return json.loads(body.decode("utf-8", "replace"))
