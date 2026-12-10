# -*- coding: utf-8 -*-
"""出口链路基准测试：直连 vs 本地代理（127.0.0.1:10809）。"""
import json, statistics, time, urllib.request, urllib.error, ssl

UA_MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
UA_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
PROXY = "http://127.0.0.1:10809"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

TARGETS = [
    ("US  ashby/perplexity", "https://api.ashbyhq.com/posting-api/job-board/perplexity", "GET", UA_WIN, None),
    ("US  greenhouse/scaleai", "https://boards-api.greenhouse.io/v1/boards/scaleai/jobs", "GET", UA_WIN, None),
    ("CN  tencent", "https://careers.tencent.com/tencentcareer/api/post/Query?pageIndex=1&pageSize=5&language=zh-cn&area=cn", "GET", UA_WIN, None),
    ("CN  bytedance", "https://jobs.bytedance.com/api/v1/search/job/posts", "POST", UA_MAC,
     b'{"keyword":"","limit":5,"offset":0,"portal_type":6,"portal_entrance":1,"language":"zh"}'),
    ("CN  alibaba", "https://talent.alibaba.com/", "GET", UA_MAC, None),
    ("US  openai/ashby", "https://api.ashbyhq.com/posting-api/job-board/openai", "GET", UA_WIN, None),
]


def fetch(url, method, ua, body, use_proxy):
    handlers = [urllib.request.HTTPSHandler(context=CTX)]
    if use_proxy:
        handlers.append(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    else:
        handlers.append(urllib.request.ProxyHandler({}))
    op = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("User-Agent", ua)
    req.add_header("Accept", "application/json, text/html, */*")
    if body:
        req.add_header("Content-Type", "application/json")
        req.add_header("Referer", "https://jobs.bytedance.com/experienced/position")
    t0 = time.time()
    with op.open(req, timeout=40) as r:
        r.read(200)
    return (time.time() - t0) * 1000


def bench(use_proxy, rounds=5):
    label = "proxy" if use_proxy else "direct"
    print(f"\n=== {label} ===")
    for name, url, method, ua, body in TARGETS:
        times, fails = [], 0
        for _ in range(rounds):
            try:
                times.append(fetch(url, method, ua, body, use_proxy))
            except Exception as e:
                fails += 1
        if times:
            p50 = statistics.median(times)
            print(f"  {name:<26} ok={len(times)}/{rounds}  p50={p50:7.0f}ms  min={min(times):6.0f}  max={max(times):6.0f}")
        else:
            print(f"  {name:<26} ALL FAILED")


if __name__ == "__main__":
    print("egress benchmark")
    for p in (False, True):
        bench(p)
