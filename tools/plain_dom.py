# -*- coding: utf-8 -*-
"""粗看渲染后正文：python tools/plain_dom.py kimi|deepseek [n]"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
name = sys.argv[1] if len(sys.argv) > 1 else "deepseek"
n = int(sys.argv[2]) if len(sys.argv) > 2 else 1500
html = (ROOT / "data" / "render" / f"{name}.html").read_text(encoding="utf-8", errors="replace")

# 只取 <body> 里的可见文本
body = html.split("<body", 1)[-1]
body = re.sub(r"<script.*?</script>", " ", body, flags=re.S)
body = re.sub(r"<style.*?</style>", " ", body, flags=re.S)
text = re.sub(r"<[^>]+>", "\n", body)
text = re.sub(r"&nbsp;", " ", text)
lines = [ln.strip() for ln in text.splitlines()]
lines = [ln for ln in lines if ln and len(ln) < 200]
print(f"== {name}: {len(lines)} lines")
print("\n".join(lines[:n]))
