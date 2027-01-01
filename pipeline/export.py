"""导出前端数据：site/data/jobs.json / insights.json / meta.json"""
from __future__ import annotations

import datetime as dt
import json
import re
import statistics
from collections import Counter, defaultdict

from . import classify, config, db

TECH_FAMILIES = ["research", "ml", "infra", "applied", "data", "product"]
DESC_LIMIT = 700


def pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    k = (len(values) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo))


CITY_ALIAS = {"New York": "New York City", "San Francisco Bay Area": "San Francisco",
              "Bay Area": "San Francisco", "北京市": "北京", "上海市": "上海",
              "深圳市": "深圳", "杭州市": "杭州", "广州市": "广州"}
CITY_DROP = {"", "中国", "美国", "United States", "USA", "Canada", "UK", "Germany",
             "远程", "Remote", "Remote-Friendly"}


def city_key(loc: str) -> str:
    """把 ATS 里的地点串归一成城市名：'San Francisco, CA | Seattle, WA' → 'San Francisco'。"""
    first = re.split(r"[|;/]", loc or "")[0].strip()
    first = first.split(",")[0].strip()
    if first.endswith("市") and len(first) <= 4:
        first = first[:-1]
    return CITY_ALIAS.get(first, first)


def interleave(jobs: list[dict], limit: int = 0) -> list[dict]:
    """按公司轮流取，避免首页被同一家公司刷屏。"""
    buckets: dict[str, list] = {}
    for j in jobs:
        buckets.setdefault(j["company_slug"], []).append(j)
    queues = list(buckets.values())
    out: list[dict] = []
    while any(queues):
        for q in queues:
            if q:
                out.append(q.pop(0))
        if limit and len(out) >= limit:
            break
    return out[:limit] if limit else out


def iso_now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def main() -> None:
    rows = db.open_postings()
    if not rows:
        raise RuntimeError("没有有效在招岗位，保留已发布数据")
    jobs = [classify.enrich(r) for r in rows]
    now = dt.datetime.now(dt.UTC)

    def days_since(iso: str) -> int | None:
        try:
            t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
            if t.tzinfo is None:
                t = t.replace(tzinfo=dt.UTC)
            return (now - t).days
        except Exception:                        # noqa: BLE001
            return None

    # ---------------- 列表（只保留技术相关族，按发布时间倒序）
    listed = [j for j in jobs if j["family"] in TECH_FAMILIES]
    listed.sort(key=lambda j: (j.get("published_at") or "", j.get("first_seen") or ""), reverse=True)

    out_jobs = []
    for j in listed:
        out_jobs.append({
            "id": j["id"], "title": j["title"], "company": j["company_slug"],
            "company_cn": j["cn"], "region": j["region"], "segment": j["segment"],
            "family": j["family"], "family_label": j["family_label"],
            "seniority": j["seniority"], "seniority_label": j["seniority_label"],
            "department": j.get("department") or "", "locations": j.get("locations") or [],
            "workplace": j.get("workplace") or "", "url": j.get("url") or "",
            "published_at": j.get("published_at") or "", "first_seen": j.get("first_seen") or "",
            "skills": j["skills"], "summary": j["summary"],
            "comp": j["comp"], "years": j["years"],
            "excerpt": re.sub(r"\s+", " ", (j.get("description") or "")[:200]).strip(),
            "list_only": not (j.get("description") or j.get("requirement")),
        })

    # ---------------- 详情按公司拆分，抽屉打开时按需加载
    details: dict[str, dict] = defaultdict(dict)
    for j in listed:
        desc = re.sub(r"^(职位描述|岗位职责|职位要求|工作职责)\s*\n+", "", j.get("description") or "")
        details[j["company_slug"]][j["id"]] = {
            "d": desc[:4000],
            "q": (j.get("requirement") or "")[:4000],
        }

    # ---------------- 聚合指标
    by_company = []
    for co in config.COMPANIES:
        mine = [j for j in jobs if j["company_slug"] == co["slug"]]
        if not mine and co["slug"] not in {r["company_slug"] for r in rows}:
            continue
        fam = Counter(j["family"] for j in mine)
        by_company.append({
            "slug": co["slug"], "name": co["name"], "cn": co["cn"], "region": co["region"],
            "segment": co["segment"], "total": len(mine),
            "families": {k: fam.get(k, 0) for k in TECH_FAMILIES},
            "new7": sum(1 for j in mine if (days_since(j.get("published_at") or "") or 99) <= 7),
            "capped": len(mine) >= config.MAX_JOBS_PER_COMPANY,
        })
    by_company.sort(key=lambda x: -x["total"])

    fam_counter = Counter(j["family"] for j in jobs)
    by_family = [{"key": k, "label": classify.FAMILY_LABELS[k], "count": v,
                  "pct": round(v / max(1, len(jobs)) * 100, 1)}
                 for k, v in fam_counter.most_common()]

    skill_counter = Counter(s for j in jobs for s in j["skills"])
    skills_top = [{"name": k, "count": v, "pct": round(v / max(1, len(jobs)) * 100, 1)}
                  for k, v in skill_counter.most_common(36)]

    # 级别分布（只统计技术族，避免被 GTM 岗位稀释）
    tech_jobs = [j for j in jobs if j["family"] in TECH_FAMILIES]
    sen_counter = Counter(j["seniority"] for j in tech_jobs)
    seniority = [{"key": k, "label": classify.SENIORITY_LABELS.get(k, k), "count": v,
                  "pct": round(v / max(1, len(tech_jobs)) * 100, 1)}
                 for k, v in sen_counter.most_common()]

    # 城市分布（拆开多城市岗位，并归一成城市名）
    city_counter = Counter(city_key(c) for j in jobs for c in (j.get("locations") or []) if c)
    for drop in CITY_DROP:
        city_counter.pop(drop, None)
    cities = [{"name": k, "count": v} for k, v in city_counter.most_common(14)]

    # 技能 × 职能：某个技能在该职能族里的渗透率（%）
    fam_totals = Counter(j["family"] for j in tech_jobs)
    skill_by_family = []
    for name, _ in skill_counter.most_common(12):
        row = {"name": name, "cells": {}}
        for fam in TECH_FAMILIES:
            total = fam_totals.get(fam, 0) or 1
            hit = sum(1 for j in tech_jobs if j["family"] == fam and name in j["skills"])
            row["cells"][fam] = round(hit / total * 100, 1)
        skill_by_family.append(row)

    # 近 21 天发布节奏
    daily = defaultdict(int)
    for j in jobs:
        d = days_since(j.get("published_at") or "")
        if d is not None and 0 <= d <= 20:
            daily[(now - dt.timedelta(days=d)).strftime("%m-%d")] += 1
    trend = [{"date": (now - dt.timedelta(days=i)).strftime("%m-%d"),
              "count": daily.get((now - dt.timedelta(days=i)).strftime("%m-%d"), 0)}
             for i in range(20, -1, -1)]

    # 最新发布（按公司轮流取样，避免单家刷屏）
    top_new = interleave(sorted(listed, key=lambda j: j.get("published_at") or "", reverse=True), 12)

    insights = {
        "generated_at": iso_now(),
        "total": len(jobs), "listed": len(out_jobs),
        "companies": len({j["company_slug"] for j in jobs}),
        "regions": dict(Counter(j["region"] for j in jobs)),
        "tech_total": len(tech_jobs),
        "city_count": len(city_counter),
        "new_7d": sum(1 for j in jobs if (days_since(j.get("published_at") or "") or 99) <= 7),
        "new_30d": sum(1 for j in jobs if (days_since(j.get("published_at") or "") or 99) <= 30),
        "by_company": by_company, "by_family": by_family, "skills": skills_top,
        "seniority": seniority, "cities": cities, "skill_by_family": skill_by_family,
        "trend": trend,
        "median_years": statistics.median([j["years"] for j in jobs if j["years"]]) if any(j["years"] for j in jobs) else None,
        "top_new": [{"id": j["id"], "title": j["title"], "company_cn": j["cn"],
                     "company": j["company_slug"], "family_label": j["family_label"],
                     "locations": j.get("locations") or [], "published_at": j.get("published_at") or ""}
                    for j in top_new],
    }

    last_run = {}
    if (config.DATA_DIR / "last_run.json").exists():
        last_run = json.loads((config.DATA_DIR / "last_run.json").read_text(encoding="utf-8"))
        for source in last_run.get("sources", []):
            if source.get("error"):
                source["error"] = "本轮采集异常，暂未更新"

    meta = {
        "generated_at": iso_now(),
        "companies": [{k: c[k] for k in ("slug", "name", "cn", "region", "segment", "source", "careers")}
                      for c in config.COMPANIES],
        "coverage_gaps": config.COVERAGE_GAPS,
        "families": [{"key": k, "label": classify.FAMILY_LABELS[k],
                      "seniorities": [{"key": s, "label": classify.SENIORITY_LABELS[s]}
                                      for s in classify.SENIORITY_LABELS]}
                     for k in TECH_FAMILIES],
        "last_run": last_run,
        "counts": {c["slug"]: sum(1 for j in jobs if j["company_slug"] == c["slug"])
                   for c in config.COMPANIES},
        "capped": [c["slug"] for c in config.COMPANIES
                   if sum(1 for j in jobs if j["company_slug"] == c["slug"]) >= config.MAX_JOBS_PER_COMPANY],
    }

    site_data = config.WEB_DIR / "data"
    site_data.mkdir(parents=True, exist_ok=True)
    for name, obj in (("jobs.json", out_jobs), ("insights.json", insights), ("meta.json", meta)):
        (site_data / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")),
                                      encoding="utf-8")
        size = (site_data / name).stat().st_size / 1024
        print(f"  {name:<14} {size:8.1f} KB")

    detail_dir = site_data / "details"
    detail_dir.mkdir(parents=True, exist_ok=True)
    for old in detail_dir.glob("*.json"):
        old.unlink()
    total_kb = 0
    for slug, obj in details.items():
        p = detail_dir / f"{slug}.json"
        p.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        total_kb += p.stat().st_size / 1024
    print(f"  details/*.json {total_kb:8.1f} KB  ({len(details)} 个公司，按需加载)")
    print(f"岗位总数 {len(jobs)}（技术族 {insights['tech_total']} / 页面展示 {len(out_jobs)}）"
          f"，覆盖城市 {insights['city_count']}，近 7 天新增 {insights['new_7d']}")


if __name__ == "__main__":
    main()
