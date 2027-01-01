"""只读数据访问层：把 SQLite 与导出文件包装成后台需要的视图。"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from pipeline import db

from . import settings


def _iso_now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def run_timestamp(iso: str | None) -> float:
    if not iso:
        return 0
    try:
        t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.UTC)
        return t.timestamp()
    except ValueError:
        return 0


def _age_seconds(iso: str | None) -> int | None:
    timestamp = run_timestamp(iso)
    return int(dt.datetime.now(dt.UTC).timestamp() - timestamp) if timestamp else None


def counts() -> dict:
    since = (dt.datetime.now(dt.UTC) - dt.timedelta(days=7)).isoformat(timespec="seconds")
    with db.connect() as conn:
        open_n = conn.execute("SELECT COUNT(*) FROM postings WHERE status='open'").fetchone()[0]
        total = conn.execute("SELECT COUNT(*) FROM postings").fetchone()[0]
        closed = conn.execute("SELECT COUNT(*) FROM postings WHERE status='closed'").fetchone()[0]
        companies = conn.execute("SELECT COUNT(DISTINCT company_slug) FROM postings").fetchone()[0]
        by_seen = conn.execute(
            "SELECT COUNT(*) FROM postings WHERE status='open' AND first_seen >= ?", (since,)).fetchone()[0]
        # 首轮采集时 first_seen 全是今天，改用 JD 发布时间，避免「新增 1.6 万」的假信号
        if by_seen >= 0.8 * max(1, open_n):
            week = conn.execute(
                "SELECT COUNT(*) FROM postings WHERE status='open' AND published_at >= ?",
                (since,)).fetchone()[0]
            basis = "published_at"
        else:
            week, basis = by_seen, "first_seen"
    return {"open": open_n, "total": total, "closed": closed, "companies": companies,
            "new_7d": week, "new_7d_basis": basis}


def last_runs(limit: int = 15) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, started_at, finished_at, stats FROM runs ORDER BY id DESC LIMIT ?",
            (limit,)).fetchall()
    out = []
    for r in rows:
        stats = json.loads(r["stats"] or "{}")
        sources = stats.get("sources") or []
        out.append({
            "id": r["id"],
            "started_at": r["started_at"],
            "finished_at": r["finished_at"],
            "new": stats.get("new", 0),
            "changed": stats.get("changed", 0),
            "closed": stats.get("closed", 0),
            "sources_ok": sum(1 for s in sources if s.get("ok")),
            "sources_failed": [s["slug"] for s in sources if not s.get("ok")],
            "fetched": sum(int(s.get("fetched") or 0) for s in sources),
            "http": stats.get("http") or {},
        })
    return out


def cost_ledger() -> dict:
    path = settings.DATA / "cost.json"
    if not path.exists():
        from pipeline import llm
        return {"month": _iso_now()[:7], "calls": 0, "input_tokens": 0, "output_tokens": 0,
                "cost_cny": 0.0, "budget_cny": llm.BUDGET_CNY, "by_purpose": {}, "recent": []}
    return json.loads(path.read_text(encoding="utf-8"))


def data_freshness() -> dict:
    out = {}
    for name in ("jobs.json", "insights.json", "report.json", "meta.json"):
        p: Path = settings.SITE / "data" / name
        out[name] = {"mtime": dt.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds"),
                     "size_mb": round(p.stat().st_size / 1024 / 1024, 2)} if p.exists() else None
    return out


def overview() -> dict:
    c = counts()
    runs = last_runs(1)
    cost = cost_ledger()
    return {
        "generated_at": _iso_now(),
        "counts": c,
        "last_run": runs[0] if runs else None,
        "last_run_age_s": _age_seconds(runs[0]["finished_at"]) if runs else None,
        "cost": {"month": cost.get("month"), "cost_cny": cost.get("cost_cny", 0),
                 "budget_cny": cost.get("budget_cny", 0), "calls": cost.get("calls", 0)},
        "data": data_freshness(),
    }


def job_detail(job_id: str) -> dict | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT p.*, c.cn, c.name FROM postings p JOIN companies c ON c.slug=p.company_slug "
            "WHERE p.id=?", (job_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    try:
        d["locations"] = json.loads(d.get("locations") or "[]")
    except json.JSONDecodeError:
        d["locations"] = []
    d["description"] = (d.get("description") or "")[:4000]
    d["requirement"] = (d.get("requirement") or "")[:4000]
    return d


def sources_health(limit: int = 10) -> list[dict]:
    """最近若干次运行里每个源的失败情况，用来发现被反爬的源。"""
    runs = last_runs(limit)
    fail: dict[str, int] = {}
    for r in runs:
        for slug in r["sources_failed"]:
            fail[slug] = fail.get(slug, 0) + 1
    return [{"slug": k, "fails": v, "window": len(runs)} for k, v in
            sorted(fail.items(), key=lambda kv: -kv[1])]
