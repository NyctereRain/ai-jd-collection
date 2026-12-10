# -*- coding: utf-8 -*-
"""规则分类器：职能族 / 级别 / 技能 / 年限 / 薪资区间。

不依赖 LLM：可离线复算、零成本、结果可解释。
"""
from __future__ import annotations

import re

from . import config

FAMILY_LABELS = {
    "research": "研究 / 科学", "ml": "算法 / 模型", "infra": "基础设施 / 平台",
    "applied": "应用 / 产品工程", "data": "数据 / 评测", "product": "产品 / 设计",
    "safety": "安全 / 合规", "gtm": "商务 / 运营", "other": "其他",
}

FAMILY_RULES: dict[str, str] = {
    "research": (r"research scientist|research engineer|researcher|research lead|研究科学家|研究员|"
                 r"研究工程师|科学家|研究实习|research intern|phd|博后|postdoc|"
                 r"\bresearch\b(?!/ engineer)"),
    "ml": (r"machine learning|ml engineer|\bml\b|算法工程师|算法专家|算法研究员|大模型|llm|"
           r"多模态|计算机视觉|自然语言|语音|推荐算法|搜索算法|广告算法|模型训练|预训练|"
           r"reinforcement learning|alignment|interpretability|evals? engineer|研究型"),
    "infra": (r"infrastructure|infra\b|platform engineer|平台|基础设施|分布式|存储|网络|"
              r"kubernetes|\bk8s\b|sre|reliability|性能|推理|训练框架|编译器|compiler|kernel|"
              r"gpu|集群|调度|capacity|数据中心|data center|运维|架构师|系统工程师|"
              r"serving|runtime|硬件|芯片|asic|\bsoc\b|risc|fpga|集成设计|accelerat"),
    "applied": (r"software engineer|前端|后端|全栈|full[- ]?stack|front[- ]?end|back[- ]?end|"
                r"客户端|移动端|桌面端|ios|android|flutter|electron|react native|"
                r"application engineer|产品工程|应用工程|软件工程师|开发工程师|研发工程师|"
                r"solutions? engineer|forward deployed|解决方案|实施|交付|技术支持|"
                r"测试开发|测试工程师|\bqa\b|\bsdet\b|自动化测试|"
                r"developer|engineer|工程师|程序|web|小程序|c端|业务开发"),
    "data": (r"data engineer|数据工程|数据开发|数据分析|data scientist|数据科学|数仓|"
             r"analytics|bi\b|评测|标注|数据标注|data annotation|数据策略|数据产品"),
    "product": (r"product manager|产品经理|产品专家|产品设计|设计师|设计专家|设计负责人|"
                r"视觉设计|体验设计|交互设计|用户体验|\bux\b|设计系统|creative|创意"),
    "safety": (r"安全|security|trust|policy|政策|合规|compliance|legal|法务|风险|risk|"
               r"privacy|隐私|governance|治理|safety|safeguard|对齐|审核|内容安全"),
    "gtm": (r"sales|销售|account executive|客户经理|marketing|市场|增长|growth|brand|品牌|"
            r"customer success|客户成功|商务|bd\b|business development|partner|合作|"
            r"operations|运营|recruit|招聘|people|人力资源|finance|财务|accounting|会计|"
            r"legal assistant|行政|采购|procurement|support|客服|communications|公关|"
            r"copywriter|文案|content marketing|内容营销|编辑|"
            r"strategy|战略|投资|本地化|localization|培训|legal counsel|解决方案销售"),
}

SENIORITY = [
    ("intern", r"实习|intern|trainee|学徒"),
    ("newgrad", r"校招|应届|new grad|graduate|校园|2026届|2025届"),
    ("junior", r"初级|junior|entry[- ]level|助理|assistant"),
    ("staff", r"专家|staff|principal|技术专家|资深专家|architect|架构师|合伙人"),
    ("lead", r"负责人|总监|director|head of|head,|\blead\b|manager|\bvp\b|chief|主管|leader"),
    ("senior", r"高级|资深|senior|\bsr\.?\b|iii\b"),
]
SENIORITY_LABELS = {"intern": "实习", "newgrad": "校招/应届", "junior": "初级", "mid": "中级",
                    "senior": "高级", "staff": "专家/Staff", "lead": "负责人/总监"}


def _score(text: str, pattern: str, weight: float = 1.0) -> float:
    return len(re.findall(pattern, text, re.I)) * weight


_FAMILY_PATTERNS = {fam: re.compile(pat, re.I) for fam, pat in FAMILY_RULES.items()}


def _body_hits(pat: re.Pattern, text: str, cap: int = 6) -> int:
    """数正文命中次数，但最多数到 cap——分数会封顶，没必要数完。"""
    n = 0
    for _ in pat.finditer(text):
        n += 1
        if n >= cap:
            break
    return n


def classify_family(title: str, department: str, body: str) -> tuple[str, float]:
    """标题权重 10，正文每族最多计 6 分——避免长正文淹没标题信号。"""
    head = f"{title} {department}".lower()
    # 少数强信号直接判定：文案/内容类岗位标题里常带 "web"，会被工程族抢走
    if re.search(r"copywriter|文案|内容营销|content marketing", head):
        return "gtm", 1.0
    body_l = body.lower()[:5000]
    scores = {}
    for fam, pat in _FAMILY_PATTERNS.items():
        t_hits = 1 if pat.search(head) else 0
        s = t_hits * 10 + _body_hits(pat, body_l)
        if s:
            scores[fam] = s
    if not scores:
        return "other", 0.0
    order = list(FAMILY_RULES)
    best = max(scores.items(), key=lambda kv: (kv[1], -order.index(kv[0])))
    total = sum(scores.values()) or 1
    return best[0], round(best[1] / total, 3)


def classify_seniority(title: str) -> str:
    t = title.lower()
    for key, pat in SENIORITY:
        if re.search(pat, t, re.I):
            return key
    return "mid"


_SKILL_ITEMS = list(config.SKILLS.items())
_SKILL_PATTERNS = [(name, re.compile(pat, re.I)) for name, pat in _SKILL_ITEMS]
SKILL_SCAN_CHARS = 3000        # 只扫正文前 3000 字：技能描述集中在这里，后面多是福利与合规声明


def extract_skills(text: str, limit: int = 8) -> list[str]:
    """逐条 search + 提前退出。

    实测：合成一条大正则反而更慢（60 个分支在每个字符位置都要尝试），
    单条预编译 search 在 1.6 万条岗位上是 10 秒级，可接受。
    """
    body = text[:SKILL_SCAN_CHARS]
    found = []
    for name, pat in _SKILL_PATTERNS:
        if pat.search(body):
            found.append(name)
            if len(found) >= limit:
                break
    return found


def years_required(body: str) -> int | None:
    pats = [r"(\d+)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:experience|exp)", r"(\d+)\s*年以上",
            r"(?:经验|工作经历)[^\d]{0,6}(\d+)\s*年", r"(\d+)\s*[-~]\s*\d+\s*年"]
    best = None
    for p in pats:
        for m in re.finditer(p, body, re.I):
            v = int(m.group(1))
            if 0 < v <= 30 and (best is None or v < best):
                best = v
    return best


def parse_comp(text: str) -> dict:
    """解析薪资区间：USD 年薪 / CNY 月薪。兼容 $320,000 — $400,000、$230K – $490K。"""
    out = {"min": None, "max": None, "currency": None, "period": None}
    t = (text.replace("\u2014", "-").replace("\u2013", "-").replace("\u2212", "-")
             .replace("\u00a0", " ").replace("−", "-"))
    usd = re.search(
        r"\$\s?([\d,]+(?:\.\d+)?)\s*([kKmM])?\s*(?:-|to)\s*\$?\s?([\d,]+(?:\.\d+)?)\s*([kKmM])?", t)
    if usd:
        def val(num_s: str, suffix: str | None) -> float:
            v = float(num_s.replace(",", ""))
            if suffix and suffix.lower() == "k":
                v *= 1_000
            elif suffix and suffix.lower() == "m":
                v *= 1_000_000
            return v
        lo, hi = val(usd.group(1), usd.group(2)), val(usd.group(3), usd.group(4))
        if hi < lo:
            lo, hi = hi, lo
        if 30_000 <= lo <= 2_000_000 and hi <= 3_000_000 and hi / max(lo, 1) <= 3:
            out.update(min=int(lo), max=int(hi), currency="USD", period="year")
            return out
    cny = re.search(r"(\d{2,3})\s*[kK]\s*-\s*(\d{2,3})\s*[kK]", t)
    if cny:
        lo, hi = int(cny.group(1)) * 1000, int(cny.group(2)) * 1000
        out.update(min=lo, max=hi, currency="CNY", period="month")
    return out


def summarize(family: str, seniority: str, skills: list[str], locations: list[str]) -> str:
    fam = FAMILY_LABELS.get(family, family)
    sen = SENIORITY_LABELS.get(seniority, seniority)
    loc = locations[0] if locations else "地点未标注"
    sk = "、".join(skills[:4]) if skills else "未识别关键词"
    return f"{sen}·{fam}｜{loc}｜关键技能：{sk}"


def enrich(job: dict) -> dict:
    """给一条岗位补充派生字段：职能族、级别、技能、年限、薪资区间、摘要。"""
    body = f"{job.get('description','')}\n{job.get('requirement','')}"
    family, conf = classify_family(job.get("title", ""), job.get("department", ""), body)
    sen = classify_seniority(job.get("title", ""))
    skills = extract_skills(body)
    job.update(
        family=family, family_label=FAMILY_LABELS.get(family, family), family_conf=conf,
        seniority=sen, seniority_label=SENIORITY_LABELS.get(sen, sen),
        skills=skills,
        years=years_required(body), comp=parse_comp(body),
        summary=summarize(family, sen, skills, job.get("locations") or []),
    )
    return job
