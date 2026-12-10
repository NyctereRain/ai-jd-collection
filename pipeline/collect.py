# -*- coding: utf-8 -*-
"""采集入口：python -m pipeline.collect [slug ...]"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
import traceback

from . import config, db, net, sources

NOW = lambda: dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def main(only: list[str] | None = None) -> int:
    rid = os.environ.get("AIJD_RID", "")
    if rid:
        print(f"[rid={rid}] collect start")
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    db.sync_companies()
    started = NOW()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    results, total_new, total_changed, total_closed = [], 0, 0, 0

    for co in config.COMPANIES:
        if only and co["slug"] not in only:
            continue
        t0 = time.time()
        print(f"[{co['slug']:>15}] fetching …", end="", flush=True)
        try:
            jobs = sources.FETCHERS[co["source"]](co)
            ms = int((time.time() - t0) * 1000)

            # Moka 系（DeepSeek / Kimi）：列表只有标题，正文按需渲染并缓存
            if co["source"] == "moka":
                pending = [j for j in jobs if not j.get("description")]
                got = 0
                for j in pending:
                    if got >= config.MAX_DETAILS_PER_RUN:
                        break
                    text = sources.fetch_moka_detail(co, j["job_id"], j["title"])
                    if text:
                        j["description"] = text
                        got += 1
                print(f"\r[{co['slug']:>15}] {len(jobs):5d} jobs  详情渲染 {got}/{len(pending)}",
                      end="")
                ms = int((time.time() - t0) * 1000)

            raw_dir = config.RAW_DIR / co["slug"]
            raw_dir.mkdir(parents=True, exist_ok=True)
            (raw_dir / f"{stamp}.json").write_text(
                json.dumps(jobs, ensure_ascii=False, indent=1), encoding="utf-8")
            new, changed = db.upsert_jobs(jobs, NOW())
            closed = db.close_missing(co["slug"], {f"{j['company_slug']}:{j['job_id']}" for j in jobs}, NOW())
            total_new += new
            total_changed += changed
            total_closed += closed
            results.append(dict(slug=co["slug"], ok=True, fetched=len(jobs), new=new,
                                changed=changed, closed=closed, ms=ms, error=None))
            print(f"\r[{co['slug']:>15}] {len(jobs):5d} jobs  +{new:<4d} ~{changed:<3d} -{closed:<3d} "
                  f"{ms/1000:5.1f}s")
        except Exception as e:                                  # noqa: BLE001
            ms = int((time.time() - t0) * 1000)
            results.append(dict(slug=co["slug"], ok=False, fetched=0, new=0, changed=0,
                                closed=0, ms=ms, error=f"{type(e).__name__}: {e}"))
            print(f"\r[{co['slug']:>15}] FAILED {ms/1000:.1f}s  {e}")
            traceback.print_exc(limit=2)

    finished = NOW()
    stats = dict(started=started, finished=finished, new=total_new, changed=total_changed,
                 closed=total_closed, sources=results, http=net.stats())
    db.record_run(started, finished, stats)
    (config.DATA_DIR / "last_run.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n总计：新增 {total_new} / 变更 {total_changed} / 关闭 {total_closed}；"
          f"HTTP {stats['http']}")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
