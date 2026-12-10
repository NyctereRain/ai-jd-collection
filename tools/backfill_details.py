# -*- coding: utf-8 -*-
"""并发补齐 Moka 系（DeepSeek / Kimi）岗位正文：python tools/backfill_details.py [workers]

Moka 站点必须无头渲染，单页约 35 秒，因此并发拉到 4 路；已渲染过的会命中缓存直接返回。
"""
from __future__ import annotations

import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import config, db, sources  # noqa: E402
from pipeline.db import content_hash  # noqa: E402

WORKERS = int(sys.argv[1]) if len(sys.argv) > 1 else 4
MOKA = [c for c in config.COMPANIES if c["source"] == "moka"]


def pending(company: dict) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, job_id, title, company_slug, locations, department FROM postings "
            "WHERE company_slug=? AND status='open' AND (description IS NULL OR description='')",
            (company["slug"],)).fetchall()
    return [dict(r) for r in rows]


def save(company: dict, row: dict, text: str) -> None:
    import json

    locs = json.loads(row.get("locations") or "[]")
    h = content_hash({"title": row["title"], "department": row.get("department") or "",
                      "description": text, "requirement": "", "locations": locs})
    with db.connect() as conn:
        conn.execute("UPDATE postings SET description=?, content_hash=? WHERE id=?",
                     (text, h, row["id"]))


def main() -> int:
    t0 = time.time()
    for co in MOKA:
        todo = pending(co)
        print(f"[{co['slug']}] 待补正文 {len(todo)} 个")
        if not todo:
            continue
        done = 0
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            futs = {pool.submit(sources.fetch_moka_detail, co, r["job_id"], r["title"]): r for r in todo}
            for fut in as_completed(futs):
                row = futs[fut]
                try:
                    text = fut.result()
                except Exception as e:                              # noqa: BLE001
                    print(f"  FAIL {row['title'][:30]}: {e}")
                    continue
                if text:
                    save(co, row, text)
                    done += 1
                print(f"  {done}/{len(todo)}  {row['title'][:40]}", flush=True)
    print(f"完成，用时 {(time.time()-t0)/60:.1f} 分钟")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
