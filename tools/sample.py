# -*- coding: utf-8 -*-
"""抽样检查分类质量：python tools/sample.py [n]"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
jobs = json.loads((ROOT / "site" / "data" / "jobs.json").read_text(encoding="utf-8"))
n = int(sys.argv[1]) if len(sys.argv) > 1 else 2

print(f"jobs={len(jobs)}")
print("--- 每家公司抽样 ---")
seen = {}
for j in jobs:
    c = j["company"]
    if seen.get(c, 0) >= n:
        continue
    seen[c] = seen.get(c, 0) + 1
    print(f"{c:<15} {j['title'][:40]:<42} fam={j['family']:<9} sen={j['seniority']:<7} "
          f"skills={','.join(j['skills'][:4])}")

print("\n--- 职能分布（页面口径）---")
agg = Counter(j["family"] for j in jobs)
for k, v in agg.most_common():
    print(f"  {k:<10} {v:>6}  {v/len(jobs)*100:5.1f}%")

print("\n--- 级别分布 ---")
sen = Counter(j["seniority"] for j in jobs)
for k, v in sen.most_common():
    print(f"  {k:<10} {v:>6}  {v/len(jobs)*100:5.1f}%")

print("\n--- 城市 Top 10 ---")
cities = Counter(c for j in jobs for c in (j.get("locations") or []) if c)
for k, v in cities.most_common(10):
    print(f"  {k:<14} {v}")
