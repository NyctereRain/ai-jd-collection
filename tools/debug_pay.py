# -*- coding: utf-8 -*-
"""调试薪资解析：python tools/debug_pay.py anthropic"""
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipeline.classify import parse_comp  # noqa: E402

slug = sys.argv[1] if len(sys.argv) > 1 else "anthropic"
conn = sqlite3.connect(ROOT / "data" / "jd.sqlite3")
rows = conn.execute("SELECT title, description FROM postings WHERE company_slug=?", (slug,)).fetchall()
print("postings:", len(rows))
has_salary = [r for r in rows if re.search(r"annual salary|salary range|pay-range|compensation", r[1] or "", re.I)]
print("mention salary:", len(has_salary))
parsed = [r for r in rows if parse_comp(r[1] or "")["min"]]
print("parsed:", len(parsed))
for title, desc in has_salary[:3]:
    m = re.search(r".{0,60}\$\s?\d[\d,]{2,}.{0,80}", desc or "")
    print("  T:", title[:40])
    print("  X:", repr(m.group(0)) if m else "no $ near")
    print("  P:", parse_comp(desc or ""))
