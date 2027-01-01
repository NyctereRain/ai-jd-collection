"""极简指标：进程内计数器 + Prometheus 文本输出。

不引 prometheus_client，是为了看清「指标就是一组带标签的计数器」这件事。
生产环境换成官方客户端即可，接口保持一致。
"""
from __future__ import annotations

import threading
import time
from collections import Counter

_lock = threading.Lock()
_counters: Counter = Counter()
_gauges: dict[str, float] = {}
_started = time.time()

HELP = {
    "aijd_collection_failed_sources": "最近采集失败源数，无记录为 -1",
    "aijd_collection_last_run_timestamp_seconds": "最近一次采集完成的 Unix 时间戳",
    "aijd_http_requests_total": "HTTP 请求数",
    "aijd_http_request_seconds_sum": "请求耗时累计（秒）",
    "aijd_refresh_total": "刷新任务次数",
    "aijd_login_failures_total": "登录失败次数",
    "aijd_postings_open": "当前在招岗位数",
    "aijd_llm_cost_cny": "本月 LLM 花费（元）",
}


def inc(name: str, labels: dict | None = None, value: float = 1.0) -> None:
    key = name + ("{" + ",".join(f'{k}="{v}"' for k, v in sorted((labels or {}).items())) + "}"
                  if labels else "")
    with _lock:
        _counters[key] += value


def gauge(name: str, value: float) -> None:
    with _lock:
        _gauges[name] = value


def render() -> str:
    lines: list[str] = []
    with _lock:
        counters = dict(_counters)
        gauges = dict(_gauges)
    emitted = {k.split("{")[0] for k in counters} | set(gauges)
    for base in sorted(emitted):
        if base in HELP:
            lines.append(f"# HELP {base} {HELP[base]}")
            lines.append(f"# TYPE {base} {'gauge' if base in gauges else 'counter'}")
    for k in sorted(counters):
        lines.append(f"{k} {counters[k]:g}")
    for k in sorted(gauges):
        lines.append(f"{k} {gauges[k]:g}")
    lines.append(f"aijd_uptime_seconds {time.time() - _started:.0f}")
    return "\n".join(lines) + "\n"
