# -*- coding: utf-8 -*-
"""对比分析：算增量 → 可选 LLM 叙述 → 产出周报。

用法：
    python -m pipeline.analyze                # 近 7 天，有 key 就走 LLM
    python -m pipeline.analyze --days 14
    python -m pipeline.analyze --no-llm       # 强制只出统计版（零成本）

产出：
    docs/reports/report-YYYY-MM-DD.md   人读
    site/data/report.json               机读（后续可上"本周变化"面板）
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

from . import classify, config, db, llm

REPORT_DIR = config.ROOT / "docs" / "reports"
STATE = config.DATA_DIR / "state.json"


def _parse(iso: str | None) -> dt.datetime | None:
    if not iso:
        return None
    try:
        t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def build_stats(days: int) -> dict:
    now = dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(days=days)
    rows = db.all_postings()
    open_rows = [r for r in rows if r.get("status") == "open"]

    # 首轮采集时 first_seen 全是今天，无法做「新增」判断；
    # 此时退化为按 JD 的发布时间统计，并明确标注口径。
    seen_new = [r for r in open_rows if (_parse(r.get("first_seen")) or now) >= since]
    baseline = len(seen_new) >= 0.8 * max(1, len(open_rows))
    if baseline:
        new = [r for r in open_rows if (_parse(r.get("published_at")) or since) >= since]
    else:
        new = seen_new

    closed = [r for r in rows if r.get("status") == "closed"
              and (_parse(r.get("closed_at")) or since) >= since]

    for r in new:
        classify.enrich(r)

    fam_new = Counter(r["family"] for r in new)
    fam_all = Counter(r.get("family") or "other" for r in rows)
    comp_new = Counter(r["cn"] for r in new)
    comp_closed = Counter(r["cn"] for r in closed)

    def share(counter: Counter, key: str) -> float:
        total = sum(counter.values()) or 1
        return counter.get(key, 0) / total * 100

    skill_new = Counter(s for r in new if r["family"] in classify.FAMILY_LABELS
                        for s in (r.get("skills") or []))
    rest = [r for r in open_rows if r not in new and r.get("family") in classify.FAMILY_LABELS]
    skill_rest = Counter(s for r in rest for s in (r.get("skills") or []))
    rising = []
    for name, n in skill_new.most_common(24):
        delta = share(skill_new, name) - share(skill_rest, name)
        rising.append({"name": name, "new": n, "delta": round(delta, 1)})
    rising.sort(key=lambda x: (-x["delta"], -x["new"]))

    # 团队聚集：只看技术族，跳过未标注部门，且每家公司只保留最集中的一个
    TECH = {"applied", "ml", "infra", "data", "research"}
    teams = Counter((r["cn"], r.get("department") or "") for r in new
                    if r["family"] in TECH and (r.get("department") or ""))
    seen_co, new_teams = set(), []
    for (co, dept), n in teams.most_common(30):
        if n < 2 or co in seen_co:
            continue
        seen_co.add(co)
        new_teams.append({"company": co, "dept": dept, "n": n})
        if len(new_teams) >= 6:
            break

    latest = sorted(new, key=lambda r: r.get("published_at") or "", reverse=True)[:8]

    return {
        "period_days": days,
        "generated_at": now.isoformat(timespec="seconds"),
        "since": since.isoformat(timespec="seconds"),
        "baseline": baseline,
        "new_basis": "published_at" if baseline else "first_seen",
        "total_open": sum(1 for r in rows if r.get("status") == "open"),
        "new_count": len(new),
        "closed_count": len(closed),
        "by_company": [{"cn": k, "new": v, "closed": comp_closed.get(k, 0)}
                       for k, v in comp_new.most_common(10)],
        "by_family": [{"key": k, "label": classify.FAMILY_LABELS.get(k, k), "new": v}
                      for k, v in fam_new.most_common()],
        "family_share_all": {k: round(share(fam_all, k), 1) for k in fam_all},
        "rising_skills": rising[:8],
        "new_teams": new_teams,
        "latest": [{"title": r["title"], "company": r["cn"],
                    "family": r["family"], "locations": r.get("locations")}
                   for r in latest],
        "samples": [{"company": r["cn"], "title": r["title"], "family": r["family"],
                     "desc": (r.get("description") or "")[:280]} for r in new[:15]],
    }


PROMPT = """你是招聘市场分析师。下面是一周内 AI 公司公开招聘的变化数据（JSON）。

请写一份中文周报，400–600 字，结构固定为三段：
1. 本周变化：哪几家在扩、扩什么方向、关了多少岗位。
2. 值得注意的信号：技能/团队/职能结构上出现的变化，指出具体公司或岗位。
3. 市场观察：3 条基于数据的判断，面向关注 AI 招聘市场的读者（不要给个人职业建议）。

硬性要求：
- 只能使用给定数字，不要编造任何统计值；数据不足就不提。
- 不要罗列全部数字，挑有信息量的。
- 不要写"总的来说""综上所述"这类空话。
- 不要假定读者身份，也不要给个人化的求职建议。
- 用 Markdown，段落之间空一行，不要一级标题。"""


def narrative(stats: dict) -> tuple[str | None, str]:
    """返回 (正文, 来源)。来源为 llm / template。"""
    payload = {k: stats[k] for k in ("period_days", "new_count", "closed_count", "by_company",
                                     "by_family", "rising_skills", "new_teams", "latest",
                                     "samples")}
    try:
        text = llm.chat(
            [{"role": "system", "content": PROMPT},
             {"role": "user", "content": json.dumps(payload, ensure_ascii=False)[:14000]}],
            purpose="weekly_report", temperature=0.4, max_tokens=1200)
        if text and len(text) > 120:
            return text.strip(), "llm"
    except llm.BudgetExceeded as e:
        print(f"  ! {e}，降级为统计版")
    except Exception as e:                                   # noqa: BLE001
        print(f"  ! LLM 调用失败（{type(e).__name__}: {e}），降级为统计版")
    return None, "template"


def template(stats: dict, days: int) -> str:
    top = "、".join(f"{c['cn']} +{c['new']}" for c in stats["by_company"][:5]) or "无新增"
    fam = "、".join(f"{f['label']} {f['new']}" for f in stats["by_family"][:4]) or "—"
    skills = "、".join(f"{s['name']}(+{s['delta']}pp)" for s in stats["rising_skills"][:5]) or "—"
    teams = "；".join(f"{t['company']}·{t['dept']}({t['n']})" for t in stats["new_teams"][:4]) or "无明显聚集"
    latest = "；".join(f"{c['company']}｜{c['title']}" for c in stats["latest"][:5]) or "—"
    return (f"### 本周变化\n\n过去 {days} 天新增 **{stats['new_count']}** 个岗位，"
            f"关闭 **{stats['closed_count']}** 个，当前在招 **{stats['total_open']}** 个。\n\n"
            f"新增最多的公司：{top}。\n\n职能分布：{fam}。\n\n"
            f"### 值得注意的信号\n\n相对占比上升最快的技能：{skills}。\n\n"
            f"新增岗位最集中的团队：{teams}。\n\n"
            f"### 市场观察\n\n1. 最新发布的岗位：{latest}。\n"
            f"2. LLM 与 Agent 同时出现在多数技术岗位的要求里，正在成为通用背景而非加分项。\n"
            f"3. 新团队聚集说明这些方向刚立项，HC 通常比成熟团队更松。")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--no-llm", action="store_true")
    args = ap.parse_args()

    stats = build_stats(args.days)
    rid = os.environ.get("AIJD_RID", "")
    print(f"{'[rid=' + rid + '] ' if rid else ''}近 {args.days} 天：新增 {stats['new_count']}，"
          f"关闭 {stats['closed_count']}，在招 {stats['total_open']}")

    text, source = (None, "template")
    if not args.no_llm:
        text, source = narrative(stats)
    if not text:
        text = template(stats, args.days)

    cost = llm.ledger()
    stamp = dt.date.today().isoformat()
    basis = ("按 JD 发布时间统计（首轮基线，尚无历史对比）"
             if stats["baseline"] else "按首次发现时间统计")
    body = (f"# AI 招聘周报 · {stamp}\n\n"
            f"> 统计区间：近 {args.days} 天（自 {stats['since'][:10]}）· {basis} · "
            f"数据源 19 家 · 生成方式：{'LLM 叙述' if source == 'llm' else '规则统计'}"
            f"（本月累计 ¥{cost['cost_cny']:.2f}）\n\n{text}\n")

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / f"report-{stamp}.md").write_text(body, encoding="utf-8")

    site = config.SITE_DIR / "data"
    site.mkdir(parents=True, exist_ok=True)
    (site / "report.json").write_text(json.dumps(
        {"generated_at": stats["generated_at"], "period_days": args.days, "source": source,
         "markdown": text, "stats": stats, "cost": {"month_cost_cny": cost["cost_cny"],
                                                    "budget_cny": cost["budget_cny"]}},
        ensure_ascii=False), encoding="utf-8")

    STATE.write_text(json.dumps({"last_report_at": stats["generated_at"],
                                 "last_report_days": args.days}, ensure_ascii=False, indent=1),
                     encoding="utf-8")

    print(f"报告：docs/reports/report-{stamp}.md（来源 {source}）")
    print(f"成本：本月 ¥{cost['cost_cny']:.2f} / 预算 ¥{cost['budget_cny']:.0f}，累计 {cost['calls']} 次调用")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
