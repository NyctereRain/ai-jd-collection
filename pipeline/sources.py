# -*- coding: utf-8 -*-
"""各招聘源适配器：统一输出规范化岗位字典。

输出字段：
  source, company_slug, job_id, title, department, locations(list), workplace,
  employment_type, url, description, requirement, published_at(ISO8601), extra
"""
from __future__ import annotations

import datetime as dt
import html
import http.cookiejar
import json
import re
import time
import urllib.request

from . import config, net

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"[ \t\u00a0]+")
NL_RE = re.compile(r"\n{3,}")


def strip_html(raw: str | None) -> str:
    """Greenhouse 返回的是「被转义过的 HTML」，必须先 unescape 再剥标签，否则标签会残留。"""
    if not raw:
        return ""
    txt = html.unescape(raw)          # &lt;div&gt; → <div>
    txt = TAG_RE.sub(" ", txt)        # 此时才是真正的标签
    txt = html.unescape(txt)          # &mdash; → —
    txt = txt.replace("\r", "")
    txt = WS_RE.sub(" ", txt)
    txt = re.sub(r" *\n *", "\n", txt)
    return NL_RE.sub("\n\n", txt).strip()


def iso_from_ms(ms) -> str:
    try:
        return dt.datetime.fromtimestamp(int(ms) / 1000, dt.timezone.utc).isoformat()
    except Exception:                       # noqa: BLE001
        return ""


def iso_from_str(s) -> str:
    if not s:
        return ""
    s = str(s).strip()
    m = re.match(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", s)
    if m:
        y, mo, d = (int(x) for x in m.groups())
        return dt.datetime(y, mo, d, tzinfo=dt.timezone.utc).isoformat()
    return ""


def _pick(*vals):
    for v in vals:
        if v:
            return v
    return ""


# ------------------------------------------------------------------ Ashby
def fetch_ashby(company: dict) -> list[dict]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{company['board']}"
    data = net.get_json(url)
    out = []
    for j in data.get("jobs", []):
        locs = [j.get("location") or ""]
        for s in j.get("secondaryLocations") or []:
            if isinstance(s, dict) and s.get("location"):
                locs.append(s["location"])
        out.append(dict(
            source="ashby", company_slug=company["slug"], job_id=str(j.get("id")),
            title=j.get("title") or "", department=_pick(j.get("department"), j.get("team")),
            locations=[x for x in dict.fromkeys(locs) if x],
            workplace=_pick(j.get("workplaceType"), "Remote" if j.get("isRemote") else ""),
            employment_type=j.get("employmentType") or "",
            url=j.get("jobUrl") or "", description=strip_html(j.get("descriptionPlain") or j.get("descriptionHtml")),
            requirement="", published_at=j.get("publishedAt") or "",
            extra={"team": j.get("team") or ""},
        ))
    return out


# ------------------------------------------------------------------ Greenhouse
def fetch_greenhouse(company: dict) -> list[dict]:
    url = (f"https://boards-api.greenhouse.io/v1/boards/{company['board']}/jobs?content=true")
    data = net.get_json(url)
    out = []
    for j in data.get("jobs", []):
        meta = {m.get("name"): m.get("value") for m in (j.get("metadata") or []) if isinstance(m, dict)}
        out.append(dict(
            source="greenhouse", company_slug=company["slug"], job_id=str(j.get("id")),
            title=j.get("title") or "", department=_pick(j.get("departments", [{}])[0].get("name")
                                                          if j.get("departments") else ""),
            locations=[(j.get("location") or {}).get("name") or ""],
            workplace=_pick(meta.get("Location Type"), ""),
            employment_type="", url=j.get("absolute_url") or "",
            description=strip_html(j.get("content") or ""), requirement="",
            published_at=_pick(j.get("first_published"), j.get("updated_at")),
            extra={"updated_at": j.get("updated_at") or "", "requisition_id": j.get("requisition_id") or ""},
        ))
    return out


# ------------------------------------------------------------------ ByteDance (ATSX)
def fetch_bytedance(company: dict) -> list[dict]:
    api = "https://jobs.bytedance.com/api/v1/search/job/posts"
    hdrs = {"User-Agent": config.USER_AGENT_MAC, "Referer": company["careers"],
            "Content-Type": "application/json"}
    out, offset, total = [], 0, None
    for _ in range(config.MAX_PAGES):
        payload = {"keyword": "", "limit": config.PAGE_SIZE, "offset": offset,
                   "job_category_id_list": [], "location_code_list": [], "subject_id_list": [],
                   "recruitment_id_list": [], "portal_type": 6, "job_function_id_list": [],
                   "portal_entrance": 1, "language": "zh"}
        data = net.post_json(api, payload, headers=hdrs)
        body = data.get("data") or {}
        items = body.get("job_post_list") or []
        total = body.get("count") or total
        if not items:
            break
        for j in items:
            city = (j.get("city_info") or {}).get("name") or ""
            city_list = [c.get("name") for c in (j.get("city_list") or []) if isinstance(c, dict)]
            out.append(dict(
                source="bytedance", company_slug=company["slug"], job_id=str(j.get("id")),
                title=j.get("title") or "",
                department=_pick((j.get("job_category") or {}).get("name"), ""),
                locations=[x for x in dict.fromkeys([city] + city_list) if x],
                workplace="", employment_type=(j.get("recruit_type") or {}).get("name") or "",
                url=f"https://jobs.bytedance.com/experienced/position/{j.get('id')}/detail",
                description=strip_html(j.get("description") or ""),
                requirement=strip_html(j.get("requirement") or ""),
                published_at=iso_from_ms(j.get("publish_time")),
                extra={"code": j.get("code") or ""},
            ))
        offset += len(items)
        if total and offset >= min(int(total), config.MAX_JOBS_PER_COMPANY):
            break
    return out


# ------------------------------------------------------------------ Tencent
def fetch_tencent(company: dict) -> list[dict]:
    api = "https://careers.tencent.com/tencentcareer/api/post/Query"
    out, page, total = [], 1, None
    for _ in range(config.MAX_PAGES):
        params = (f"?timestamp={int(dt.datetime.now().timestamp()*1000)}&countryId=&cityId=&bgIds="
                  f"&productId=&categoryId=&parentCategoryId=&attrId=&keyword=&pageIndex={page}"
                  f"&pageSize={config.PAGE_SIZE}&language=zh-cn&area=cn")
        data = net.get_json(api + params)
        body = data.get("Data") or {}
        posts = body.get("Posts") or []
        total = body.get("Count") or total
        if not posts:
            break
        for p in posts:
            pid = str(p.get("PostId") or "")
            out.append(dict(
                source="tencent", company_slug=company["slug"], job_id=pid,
                title=(p.get("RecruitPostName") or "").strip(),
                department=_pick(p.get("CategoryName"), p.get("BGName")),
                locations=[x for x in [p.get("LocationName") or "", p.get("CountryName") or ""] if x],
                workplace="", employment_type=p.get("RecruitTypeName") or "",
                url=p.get("PostURL") or f"https://careers.tencent.com/jobdesc.html?postId={pid}",
                description=strip_html(p.get("Responsibility") or ""),
                requirement=strip_html(p.get("Requirement") or ""),
                published_at=iso_from_str(p.get("LastUpdateTime")),
                extra={"recruit_post_id": p.get("RecruitPostId")},
            ))
        page += 1
        if total and (page - 1) * config.PAGE_SIZE >= min(int(total), config.MAX_JOBS_PER_COMPANY):
            break
    return out


# ------------------------------------------------------------------ Alibaba
def fetch_alibaba(company: dict) -> list[dict]:
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar),
        urllib.request.ProxyHandler({"http": config.PROXY, "https": config.PROXY})
        if config.PROXY_ENABLED else urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=net._CTX),
    )
    opener.addheaders = [("User-Agent", config.USER_AGENT_MAC), ("Accept-Language", "zh-CN,zh;q=0.9")]
    with opener.open("https://talent.alibaba.com/", timeout=config.TIMEOUT) as r:
        r.read(1000)
    xsrf = next((c.value for c in jar if c.name == "XSRF-TOKEN"), "")
    api = "https://talent.alibaba.com/position/search"
    out, page, total = [], 1, None
    for _ in range(config.MAX_PAGES):
        payload = json.dumps({"channel": "group_official_site", "language": "zh",
                              "pageIndex": page, "pageSize": config.PAGE_SIZE, "keyword": ""}).encode()
        req = urllib.request.Request(api, data=payload, method="POST")
        req.add_header("User-Agent", config.USER_AGENT_MAC)
        req.add_header("Content-Type", "application/json")
        req.add_header("X-XSRF-TOKEN", xsrf)
        req.add_header("Referer", "https://talent.alibaba.com/position/search")
        with opener.open(req, timeout=config.TIMEOUT) as r:
            body = json.loads(r.read().decode("utf-8", "replace"))
        content = body.get("content") or {}
        rows = content.get("datas") or []
        total = content.get("totalCount") or total
        if not rows:
            break
        for p in rows:
            locs = p.get("workLocations")
            if isinstance(locs, str):
                locs = [locs]
            locs = [x for x in (locs or []) if x]
            exp = p.get("experience") or {}
            out.append(dict(
                source="alibaba", company_slug=company["slug"], job_id=str(p.get("id")),
                title=(p.get("name") or "").strip(),
                department=_pick(p.get("department"), p.get("categoryName")),
                locations=locs, workplace="", employment_type="",
                url="https://talent.alibaba.com" + (p.get("positionUrl") or ""),
                description=strip_html(p.get("description") or ""),
                requirement=strip_html(p.get("requirement") or ""),
                published_at=iso_from_ms(p.get("publishTime") or p.get("modifyTime")),
                extra={"degree": p.get("degree") or "", "exp_from": exp.get("from"),
                       "exp_to": exp.get("to"), "batch": p.get("batchName") or ""},
            ))
        page += 1
        if total and (page - 1) * config.PAGE_SIZE >= min(int(total), config.MAX_JOBS_PER_COMPANY):
            break
    return out


# ------------------------------------------------------------------ 飞书招聘 (ATSX SaaS)
def fetch_feishu(company: dict) -> list[dict]:
    board = company["board"]
    base = f"https://{board}.jobs.feishu.cn"
    api = base + "/api/v1/search/job/posts"
    hdrs = {"User-Agent": config.USER_AGENT_MAC, "Referer": base + "/index/",
            "Content-Type": "application/json"}
    out, offset, total = [], 0, None
    for _ in range(config.MAX_PAGES):
        payload = {"keyword": "", "limit": config.PAGE_SIZE, "offset": offset,
                   "job_category_id_list": [], "location_code_list": [], "subject_id_list": [],
                   "recruitment_id_list": [], "portal_type": 6, "job_function_id_list": [],
                   "portal_entrance": 1, "language": "zh"}
        data = net.post_json(api, payload, headers=hdrs)
        body = data.get("data") or {}
        items = body.get("job_post_list") or []
        total = body.get("count") or total
        if not items:
            break
        for j in items:
            city = (j.get("city_info") or {}).get("name") or ""
            cats = j.get("job_category") or {}
            out.append(dict(
                source="feishu", company_slug=company["slug"], job_id=str(j.get("id")),
                title=(j.get("title") or "").strip(),
                department=_pick(cats.get("name") if isinstance(cats, dict) else cats, ""),
                locations=[city] if city else [],
                workplace="", employment_type=(j.get("recruit_type") or {}).get("name") or "",
                url=f"{base}/index/position/{j.get('id')}/detail",
                description=strip_html(j.get("description") or ""),
                requirement=strip_html(j.get("requirement") or ""),
                published_at=iso_from_ms(j.get("publish_time")),
                extra={"code": j.get("code") or ""},
            ))
        offset += len(items)
        if total and offset >= min(int(total), config.MAX_JOBS_PER_COMPANY):
            break
    return out


FETCHERS = {
    "ashby": fetch_ashby,
    "greenhouse": fetch_greenhouse,
    "bytedance": fetch_bytedance,
    "tencent": fetch_tencent,
    "alibaba": fetch_alibaba,
    "feishu": fetch_feishu,
    "moka": None,      # 见下方 fetch_moka（依赖 render 模块）
}


# ------------------------------------------------------------------ Moka（无头渲染）
# Moka 的接口返回加密体（{"data": "<密文>", "necromancer": "<nonce>"}），因此改为渲染 DOM 抽取。
CITY_RE = re.compile(r"(北京|上海|深圳|杭州|广州|成都|南京|武汉|西安|苏州|合肥|长沙|厦门|"
                     r"珠海|无锡|香港|新加坡|乌兰察布|远程|美国|日本)")
JOB_LINK_RE = re.compile(r'<a[^>]+href="([^"]*?#/job/([0-9a-f\-]{36}))"')
JD_MARKERS = ("职位描述", "岗位职责", "职位要求", "岗位要求", "工作职责", "职责描述")
JD_STOP = re.compile(r"^(申请职位|分享|首页|职位列表|职位详情|扫码联系|Powered|©|京ICP|"
                     r"京公网安备|隐私政策|Cookie)", re.I)
NOISE = {"急", "急聘", "新", "HOT", "NEW"}


def _split_cities(line: str) -> list[str]:
    parts = [p for p in re.split(r"[\s·/、|]+", line) if p]
    if parts and all(CITY_RE.fullmatch(p.rstrip("市")) for p in parts):
        return parts
    return []


def _block_lines(block: str) -> list[str]:
    txt = re.sub(r"<script.*?</script>", " ", block, flags=re.S)
    txt = TAG_RE.sub("\n", txt)
    txt = html.unescape(txt).replace("\u200b", "")
    out = []
    for ln in txt.splitlines():
        ln = re.sub(r"\s+", " ", ln).strip()
        if ln:
            out.append(ln)
    return out


def fetch_moka(company: dict) -> list[dict]:
    from . import render                                        # 延迟导入，避免无浏览器时影响其他源

    page = render.cached_dump(company["careers"], company["slug"], "list")
    anchors = list(JOB_LINK_RE.finditer(page))
    jobs, seen = [], set()
    for i, m in enumerate(anchors):
        href, jid = m.group(1), m.group(2)
        if jid in seen:
            continue
        seen.add(jid)
        end = anchors[i + 1].start() if i + 1 < len(anchors) else min(len(page), m.start() + 3000)
        lines = _block_lines(page[m.start():end])

        title, title_idx, cities, dept = "", -1, [], ""
        for idx, ln in enumerate(lines):
            if ln in NOISE or len(ln) < 2:
                continue
            if _split_cities(ln):
                cities.extend(_split_cities(ln))
                continue
            if not title:
                title, title_idx = ln, idx
        if not title:
            continue
        for idx, ln in enumerate(lines):
            if idx <= title_idx or ln == title:
                continue
            if 2 <= len(ln) <= 18 and ("/" in ln or ln.endswith("部门") or ln.endswith("研发")
                                       or ln.endswith("运维") or ln.endswith("职能")):
                dept = ln
                break
        jobs.append(dict(
            source="moka", company_slug=company["slug"], job_id=jid,
            title=title, department=dept,
            locations=list(dict.fromkeys(cities)), workplace="", employment_type="",
            url=href if href.startswith("http") else company["careers"].split("#")[0] + href,
            description="", requirement="", published_at="",
        ))
    return jobs


def _jd_text(page: str, title: str) -> str:
    lines = _block_lines(page)
    start = 0
    for i, ln in enumerate(lines):
        if any(ln.startswith(mk) for mk in JD_MARKERS):
            start = i
            break
    chunk = []
    for ln in lines[start:]:
        if JD_STOP.match(ln):
            break
        chunk.append(ln)
        if sum(len(x) for x in chunk) > 3800:
            break
    text = "\n".join(chunk)
    return text if len(text) > 60 else ""


def fetch_moka_detail(company: dict, job_id: str, title: str) -> str:
    """按需渲染单个岗位详情并落盘缓存；同一岗位不重复渲染。"""
    import json as _json

    from . import render

    cache = config.DATA_DIR / "details_cache" / company["slug"] / f"{job_id}.json"
    if cache.exists():
        return _json.loads(cache.read_text(encoding="utf-8")).get("text", "")
    base = company.get("detail_base") or (company["careers"].split("#")[0] + "#/job/")
    try:
        page = render.dump_dom(base + job_id, wait_ms=9000, height=2200)
        text = _jd_text(page, title)
    except Exception as e:                                      # noqa: BLE001
        print(f"    detail render failed {job_id}: {e}")
        text = ""
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(_json.dumps({"title": title, "text": text}, ensure_ascii=False), encoding="utf-8")
    time.sleep(0.8)
    return text


FETCHERS["moka"] = fetch_moka
