# -*- coding: utf-8 -*-
"""检查渲染后的 DOM 结构：python tools/inspect_dom.py kimi|deepseek"""
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
name = sys.argv[1] if len(sys.argv) > 1 else "kimi"
html = (ROOT / "data" / "render" / f"{name}.html").read_text(encoding="utf-8", errors="replace")

print(f"== {name} len={len(html)}")
print("-- classes --")
cls = Counter()
for m in re.finditer(r'class="([^"]{1,80})"', html):
    for c in m.group(1).split():
        cls[c] += 1
for c, n in cls.most_common(18):
    print(f"   {c:<40} {n}")

print("-- job-ish anchors --")
jobs = re.findall(r'<a[^>]+href="(#/job/[^"]+|/job/[^"]+)"[^>]*>(.{0,200}?)</a>', html, re.S)
print(f"   count={len(jobs)}")
for href, inner in jobs[:4]:
    text = re.sub(r"<[^>]+>", " ", inner)
    text = re.sub(r"\s+", " ", text).strip()
    print(f"   {href} :: {text[:120]}")

print("-- script json blobs --")
for m in re.finditer(r'<script[^>]*>(.{200,4000}?)</script>', html, re.S):
    body = m.group(1)
    if "job" in body.lower() or "position" in body.lower():
        print("   ", body[:400].replace("\n", " "))
        break

print("-- 职位 title attributes --")
titles = [t for t in re.findall(r'title="([^"]{3,60})"', html)]
print("   ", titles[:12])
