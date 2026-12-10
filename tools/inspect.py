# -*- coding: utf-8 -*-
"""查看指定职能族的标题样本：python tools/inspect.py product 8"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
jobs = json.loads((ROOT / "site" / "data" / "jobs.json").read_text(encoding="utf-8"))
fam = sys.argv[1] if len(sys.argv) > 1 else "product"
n = int(sys.argv[2]) if len(sys.argv) > 2 else 8

rows = [j for j in jobs if j["family"] == fam]
print(f"{fam}: {len(rows)} 条")
for j in rows[:n]:
    print(f"  {j['company_cn']:<10} | {j['title'][:52]:<54} | {j['seniority']:<7} | {j['department'][:22]}")
