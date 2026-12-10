# AI JD Collection — 技术可行性与落地方案

> 版本 v1 · 2026-12-10 · 基于当日对 10+ 家头部 AI 公司招聘系统的实测
> 目标：持续采集头部 AI 公司的 JD → 结构化 / 分类 / 趋势分析 → 输出可访问的 Web 页面

---

## 0. 结论先行

| 判断 | 结论 |
|---|---|
| 技术可行性 | **高**。头部 AI 公司绝大部分把招聘托管在 3 家 ATS（Greenhouse / Ashby / Lever），它们都提供**公开、免鉴权、结构化 JSON**。不需要爬虫、不需要代理池、不需要无头浏览器。 |
| 真正的难点 | 不在"抓"，在**"养"**：岗位去重、上下线判定、抽取质量评估、长期无人工干预。 |
| 首版可行性 | 1 人 1 周可做出 P0（5 家公司 + 日报）；3 周可做出可对外访问的站点。 |
| 成本 | MVP **¥0/月**（GitHub Actions + Pages）；正式版 **¥30–100/月**（LLM + 可选域名/小服务器）。 |
| 服务器 | **不需要买**，除非要做中国公司 + 反爬兜底。 |
| 域名 | **可选**，用 `*.pages.dev` 也能访问；要"像个产品"再买（约 ¥70–120/年）。 |

---

## 1. 实测数据源地图（2026-12-10 抓取）

### 1.1 可直接对接的 ATS 公开接口（免鉴权、含全文、含发布时间）

| 公司 | 平台 | 接口 | 实测在招数 |
|---|---|---|---|
| OpenAI | Ashby | `api.ashbyhq.com/posting-api/job-board/openai` | 883 |
| Anthropic | Greenhouse | `boards-api.greenhouse.io/v1/boards/anthropic/jobs` | 693 |
| Databricks | Greenhouse | `.../boards/databricks/jobs` | 819 |
| Scale AI | Greenhouse | `.../boards/scaleai/jobs` | 161 |
| Perplexity | Ashby | `.../job-board/perplexity` | 146 |
| Sierra | Ashby | `.../job-board/sierra` | 198 |
| Harvey | Ashby | `.../job-board/harvey` | 347 |
| Cohere | Ashby | `.../job-board/cohere` | 110 |
| ElevenLabs | Ashby | `.../job-board/elevenlabs` | 88 |
| Lovable | Ashby | `.../job-board/lovable` | 80 |
| Thinking Machines | Ashby | `.../job-board/thinkingmachines` | 59 |
| Suno | Ashby | `.../job-board/suno` | 50 |
| Runway | Ashby | `.../job-board/runway` | 3 |
| Hugging Face | Workable | `apply.workable.com/api/v1/widget/accounts/huggingface` | 9 |

字段质量（实测）：
- **Ashby**：`title / department / team / location / secondaryLocations / workplaceType / isRemote / employmentType / publishedAt / jobUrl / descriptionPlain`（纯文本正文，直接可喂 LLM）
- **Greenhouse**：`title / location.name / metadata(Location Type) / updated_at / first_published / absolute_url / content`（HTML 正文），**详情页含薪资区间**（实测 Anthropic 有 `$190,000–$235,000`）

### 1.2 需要单独适配的自建站（有 JSON，但路径各异）

| 公司 | 状态 |
|---|---|
| Amazon | ✅ `www.amazon.jobs/en/search.json` 可直接返回 JSON |
| 腾讯 | ✅ `careers.tencent.com/tencentcareer/api/post/Query` 可返回 JSON |
| Microsoft | ⚠️ 有 JSON 接口，但 TLS/上下文校验严格，需处理证书与 UA |
| NVIDIA | ⚠️ Workday，需 POST + `cxs` 接口，可行但要摸参数 |
| ByteDance / 字节 | ⚠️ 接口存在但返回非标准 JSON（需处理 gzip/签名参数） |
| Google / DeepMind、Meta、Apple、xAI、Mistral、Cursor | ❌ 无稳定公开接口（GraphQL/batchexecute/私有签名），需 Playwright 兜底 |

### 1.3 关键词分类的初步结果（8 家 / 3,357 个在招岗位）

| 职能族 | 占比 |
|---|---|
| GTM / 运营 / 其他 | 33.3% |
| **应用 & 产品工程** | **31.9%** |
| ML / Infra / 系统 | 12.7% |
| 安全 / 政策 / 法务 / 合规 | 12.1% |
| 研究 / 科学 | 5.5% |
| 产品 / 设计 | 3.6% |
| 数据 | 0.9% |

**对你（互联网开发者）的直接含义**：纯研究岗只有 ~5%，且基本要求 PhD/顶会；**真正的入口是"应用 & 产品工程 + Infra/平台"这 ~45%**，其次是安全/合规工程（12%，供给稀缺）。这个结论本身就是这套系统要持续产出的东西。

---

## 2. 参考架构（6 层，每层都可独立替换）

```
① 采集层  adapters/{ashby,greenhouse,lever,amazon,tencent,...}
             ↓ 并发 + 限速 + 失败重试 + 每源健康度
② 原始层   raw/{source}/{yyyy-mm-dd}/{job_id}.json  (不可变快照, 含抓取时间)
             ↓ 内容哈希 sha256(正文)
③ 规范层   postings (统一 schema, 见 §4) + posting_versions (变更历史)
             ↓ 仅增量（新 job / 正文哈希变化）
④ 抽取层   LLM → JSON Schema 严格校验 → 置信度 → 人工抽检集
             ↓ 落库：role_family / seniority / skills[] / comp / 团队标签
⑤ 分析层   指标 SQL + 周报生成（趋势、结构、薪资带、新团队信号）
             ↓ 产出 posts.json / trends.json / report.md
⑥ 展示层   Next.js(Astro) 静态生成 + 客户端筛选 + 全文检索
             部署 Cloudflare Pages / GitHub Pages，每日重建
```

**关键设计决策（这几条决定了系统能不能活过半年）**

1. **原始快照不可变**。每次抓到先落 raw JSON，再解析。ATS 改字段、抽取 prompt 改版时，可以离线重放，不用重新抓。
2. **身份键 = `(source, company_slug, ats_job_id)`，变更检测 = `content_hash`**。不要用 URL 或标题当主键（URL 会变、同名岗位会重发）。
3. **上下线用"缺席判定"**：连续 N 次抓取未出现 → `closed`。记录 `first_seen / last_seen / closed_at`，这是**唯一能产出"招聘速度"信号的字段**（存续天数 ≈ 岗位填补难度）。
4. **多城市岗位是一条 posting + `locations[]`**，不是多条（否则统计会被湾区岗位严重放大）。
5. **LLM 只做"结构化"，不做"结论"**。抽取输出必须带 `evidence`（原文片段），否则无法校验、无法解释。
6. **页面是静态的，数据是 JSON**。不要一上来搞数据库 + 后端服务，静态站足够撑到 1 万条岗位，且零运维、零成本、天然抗流量。

---

## 3. 数据模型（最小可用）

```sql
companies(id, name, slug, region, segment, careers_url, ats)

postings(
  id, company_id, source, ats_job_id,
  title, department, team,
  locations_json, workplace_type, employment_type,
  url, description_text,
  first_seen, last_seen, updated_at, status, closed_at,
  content_hash
)

posting_versions(posting_id, content_hash, seen_at, raw_path)

extractions(                      -- 与 posting_version 绑定，可重跑
  posting_id, version_hash, model, prompt_version,
  role_family, sub_family, seniority, years_min, years_max,
  skills_json, comp_min, comp_max, comp_currency, comp_period,
  visa_support, remote_policy, team_focus,
  confidence, evidence_json, created_at
)

skills(id, canonical, aliases)          -- RL / Post-training / Evals / vLLM / CUDA / RAG ...
role_taxonomy(id, family, parent_id)    -- 两级足够，别做五级
runs(id, started_at, finished_at, stats_json, errors_json)   -- 每次采集的体检报告
```

**去重规则**：同一 `ats_job_id` 复现 → 合并；`title + team + 地点` 相似度 > 0.92 且间隔 < 7 天 → 标记 `suspected_duplicate`，页面只显示主条。

---

## 4. 抽取与分类：LLM 怎么用才靠谱

- **输入**：`descriptionPlain`（Ashby 已有；Greenhouse 用 HTML 转文本），裁剪到 ~6k token（去掉 EEO、隐私声明、福利套话——这些占 40%+ 篇幅，且对分类无信息量）。
- **输出**：固定 JSON Schema（`role_family` 枚举 8 值、`seniority` 枚举 6 值、`skills[]` 规范词表、`comp` 数字、`evidence` 片段）。
- **省钱三招**：① 标题 + 部门先走规则/embedding 粗分类，只对模糊的走 LLM；② 正文哈希未变就跳过；③ 批量 + 缓存（同一公司的"关于我们"段落几乎完全相同，命中缓存后输入成本降一个数量级）。
- **质量闭环**：人工标注 30–50 条黄金集，每次改 prompt 跑一遍，盯 `role_family` 准确率、`seniority` 准确率、`skills` F1。低于阈值不准上线。
- **成本量级**：全量 1 万条首刷 ≈ 2,000 万 token 输入；按国产模型 ¥1–4/百万 token 计，**首刷 ¥20–80，之后每月增量 ¥5–20**。以官网实时价为准。

---

## 5. 分析层：回答"AI 公司到底要什么人"

不是"把 JD 列出来"，而是产出一组可复用的指标：

| 指标 | 定义 | 回答什么问题 |
|---|---|---|
| 存量 / 增量 | open roles 数 / 每周新增 | 谁在扩张，谁在冻结 |
| 存续中位数 | `closed_at - first_seen` | 哪类岗位最难招（越长越缺人） |
| 职能结构 | `role_family` 分布 | 这家公司的"形状"：研究型 / 产品型 / 交付型 |
| 技能共现 | 技能 × 职能矩阵 | RL infra 岗到底要 CUDA 还是 K8s |
| 级别结构 | seniority 分布 | 团队是"倒三角"还是"金字塔" |
| 新团队信号 | 同一新 `team` 名 30 天内 ≥3 条 | 公司正在开的新方向（领先指标） |
| 地点 / 远程 | locations 聚合（城市归一） | 是否有非湾区/远程入口 |

**周报模板**：本周新增 N 条 / 关闭 M 条 → 三家扩张最快的公司 → 冒出的新团队 → 占比上升最快的 5 个技能 → 最新发布的关键岗位。

---

## 6. 合规边界（认真对待，否则站会被投诉下线）

- ✅ 只抓**公开**招聘页面；遵守 `robots.txt`；单源 QPS ≤ 1，带正常 UA，不并发轰炸。
- ✅ 展示**摘要 + 原文链接**，不整篇转载（JD 文本有著作权，且公司会改）。原始全文只存内部库。
- ✅ 标注来源与抓取时间，提供"删除/更正"入口。
- ❌ 不做 BOSS 直聘 / 猎聘 / LinkedIn / Indeed（ToS 明确禁止抓取，且有反爬与法律风险）。
- ❌ 不采集招聘者个人信息（姓名/邮箱/电话），只留公司级信息。
- ⚠️ 中国公司：官网 JD 属公开经营信息，风险低；但**页面公开展示全文**更容易触发投诉，坚持"摘要 + 链接"。

---

## 7. 部署与成本：三档方案

| 方案 | 组成 | 月成本 | 大陆访问 | 适合 |
|---|---|---|---|---|
| **A. 零成本** | GitHub Actions（采集+重建）+ Cloudflare Pages（托管）+ `*.pages.dev` | **¥0** | 一般（偶发慢） | 先跑起来，验证价值 |
| **B. 轻产品**（推荐） | A + 自有域名 + LLM API + Cloudflare 缓存 | **¥30–100** | 一般偏慢 | 想对外分享、写进简历 |
| **C. 稳定自托管** | 香港/新加坡轻量服务器（¥24–60）+ 域名 + Cloudflare 代理 + 可选 Playwright | **¥60–150** | 较好 | 要抓中国公司 / 需要兜底渲染 |

**关于服务器**：MVP 不需要。只有两种情况才需要：① 抓 Google/Meta/字节这类无公开接口的站（需要 Playwright + 稳定出口 IP）；② GitHub Actions 的 cron 延迟让你无法接受（实测 cron 常延迟 10–30 分钟，public repo 连续 60 天无提交会**自动停用** scheduled workflow——这是最容易踩的坑，替代方案是 Cloudflare Workers Cron Triggers）。

**关于域名**：不是必需品。`xxx.pages.dev` 直接可访问。要买的话 `.com` 约 ¥70–120/年；若用**大陆服务器 + 自有域名**必须 ICP 备案（7–20 工作日，个人可办），用 Cloudflare/香港则不需要备案，但大陆访问速度不稳定。

---

## 8. 前置条件

运行这套系统需要准备的东西（全部为通用项，与使用者身份无关）：

| # | 事项 | 说明 | 是否必须 |
|---|---|---|---|
| 1 | 公司清单 | 默认 19 家，可在 `pipeline/config.py` 增删 | 必须 |
| 2 | Python 3.11+ | 采集、导出、分析都只用标准库 | 必须 |
| 3 | 无头浏览器 | 仅 Moka 系（DeepSeek / Kimi）需要，Edge/Chrome/Chromium 任一 | 条件必须 |
| 4 | LLM API Key | 可选；不填则周报降级为规则统计 | 可选 |
| 5 | 服务器 / 域名 | 想公网访问才需要，见 `docs/03-deploy.md` | 可选 |

采集与展示都是只读公开数据，不需要任何平台账号。

---

## 9. 路线图

| 阶段 | 内容 | 产出 |
|---|---|---|
| **P0 打通** | 3 个 ATS 适配器、快照、SQLite、CLI 输出 | 终端里能看"今天新增 42 个岗位" |
| **P1 可用** | 19 家公司、规则分类、上下线判定、静态页面（筛选+搜索） | 可访问的网站 |
| **P2 结构化** | 指标层 + 周报 + 技能矩阵 + 级别/地域分布 | 每周自动生成的趋势报告 |
| **P3 后台** | FastAPI 控制台、作业调度、成本台账、指标 | 可运维的服务 |
| **P4 扩面** | 更多公司适配器、Playwright 兜底、语义搜索 | 覆盖 50+ 公司 |

---

## 10. 风险登记

| 风险 | 概率 | 影响 | 缓解 |
|---|---|---|---|
| ATS 改字段/关接口 | 中 | 高 | 适配器隔离 + 原始快照 + 每日 schema 校验告警 |
| 公司换 ATS（如 Greenhouse→Ashby） | 中 | 中 | `companies.source` 可配置 + 探测脚本 |
| 反爬/封 IP | 低（ATS 场景） | 中 | 低频、正常 UA、必要时换源 |
| 规则分类漂移 | 中 | 中 | 黄金集抽检 + 置信度字段 |
| 数据"看起来对但错" | 高 | 高 | 抽样脚本 + 口径说明 + 只展示摘要 |
| 大陆访问慢 | 高 | 低 | Cloudflare 缓存、静态化、就近部署 |
| 成本失控 | 低 | 低 | 缓存 + 增量 + 月度预算刹车 |

---

## 11. 关键取舍记录

1. **公司范围**：19 家（美 12 / 中 7），覆盖模型实验室、基础设施、应用层与大厂 AI 部门。
2. **分类方式**：规则加权而非 LLM 抽取——可离线复算、零成本、结果可解释；LLM 仅用于周报叙述。
3. **首版形态**：先出可运行的站点，再做分析报告——"每周更新的数据"本身就是价值。
4. **薪资**：中国区几乎不披露，美国样本不足以分职能比较，因此不做薪资榜（单条岗位仍展示披露值）。
5. **不做个人匹配**：页面只呈现市场结构，不针对任何特定背景给建议。
