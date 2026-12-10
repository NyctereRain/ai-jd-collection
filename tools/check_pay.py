# -*- coding: utf-8 -*-
"""检查 JD 里薪资区间的书写格式：python tools/check_pay.py anthropic"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
slug = sys.argv[1] if len(sys.argv) > 1 else "anthropic"
d = json.loads((ROOT / "site" / "data" / "details" / f"{slug}.json").read_text(encoding="utf-8"))

money = re.compile(r"\$\s?\d[\d,]{2,}")
shown = 0
for k, v in d.items():
    t = f"{v.get('d','')}\n{v.get('q','')}"
    hits = list(money.finditer(t))
    if len(hits) >= 2:
        m = hits[0]
        print("CTX:", repr(t[max(0, m.start() - 110): m.start() + 60]).replace("\\n", " "))
        shown += 1
    if shown >= 4:
        break
print("total postings:", len(d), "with >=2 money tokens:", shown)
print("pattern used by parser:", r"\$\s?([\d,]{4,9})\s*(?:-|–|to)\s*\$?\s?([\d,]{4,9})")
