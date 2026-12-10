# AI JD Collection

[![CI](https://github.com/NyctereRain/ai-jd-collection/actions/workflows/ci.yml/badge.svg)](https://github.com/NyctereRain/ai-jd-collection/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)
![Coverage](https://img.shields.io/badge/coverage-65%25-brightgreen)

持续采集**中美头部 AI 公司**的公开招聘信息（JD），统一解析为职能、级别、技能与地域，产出可筛选、可对比的市场结构统计。交付为静态站点（橙色主题）+ 可选的后台控制台。

> 数据全部来自公司官方招聘系统（ATS）的公开接口，不使用第三方招聘平台，不绕过登录或验证。

![总览](docs/shots/02-hero.png)

## 快速开始

```powershell
# 1) 启动本地站点（默认 http://127.0.0.1:8787）
.\serve.ps1

# 2) 更新数据（采集 + 导出 + 周报，约 5–10 分钟）
.\refresh.ps1
.\refresh.ps1 -NoLlm          # 只出统计版报告，零 LLM 成本
```

手工执行等价于：

```powershell
python -m pipeline.collect      # 采集 19 家，写入 data/jd.sqlite3
python -m pipeline.export       # 生成 site/data/*.json
python -m pipeline.analyze --days 7   # 生成 docs/reports/report-*.md
python -m http.server 8787 --bind 127.0.0.1 --directory site
```

## 分析层（可选 LLM）

`pipeline.analyze` 做两件事：

1. **结构化对比**（零成本）：新增 / 关闭 / 按公司与职能的分布、相对占比上升的技能、新团队聚集信号、与你画像接近的新岗。
2. **叙述周报**（可选）：把上面的统计 + 15 条抽样 JD 交给 DeepSeek，写成 400–600 字三段式周报。

产出：`docs/reports/report-YYYY-MM-DD.md`、`site/data/report.json`、`data/cost.json`（token 账本）。

**没有 key 也能跑**：自动降级为规则模板版，页面与采集完全不受影响。配置方式见 `.env.example`（项目根目录建 `.env`，已被 gitignore）。

**预算刹车**：`AIJD_BUDGET_CNY`（默认 ¥50/月），到顶后 LLM 步骤自动跳过并打印原因，不会因为脚本 bug 烧钱。

## 覆盖范围

| 公司 | 地区 | 数据系统 | 在招（首次采集） |
|---|---|---|---|
| OpenAI / Perplexity / Sierra / Harvey / Cohere / ElevenLabs / Lovable / Suno / Thinking Machines | 美国 | Ashby 公开 API | 883 / 146 / 198 / 347 / 110 / 88 / 80 / 50 / 59 |
| Anthropic / Databricks / Scale AI | 美国 | Greenhouse 公开 API | 693 / 819 / 161 |
| 字节跳动 | 中国 | 飞书招聘（ATSX） | 6,000+ |
| 阿里巴巴 | 中国 | talent.alibaba.com | 4,301 |
| 腾讯 | 中国 | careers.tencent.com | 2,037 |
| MiniMax / 智谱 GLM | 中国 | 飞书招聘 SaaS | 190 / 237 |
| DeepSeek 深度求索 | 中国 | talent.deepseek.com → Moka（无头渲染） | 32 |
| 月之暗面 Kimi | 中国 | app.mokahr.com（无头渲染） | 14 |

合计 **16,445** 条在招岗位、19 家公司（2026-12-11）。

未覆盖：Google DeepMind / Meta AI / xAI / Mistral / Cursor（私有接口或需会话签名），详见站点「数据源」一节。

## 目录结构

```
ai-jd-collection/
├─ pipeline/
│  ├─ config.py      # 公司清单、采集参数、技能词典（改这里即可定制）
│  ├─ net.py         # HTTP：国内直连 / 境外走代理 + 重试 + 限速 + 降级
│  ├─ sources.py     # 7 类适配器：ashby / greenhouse / bytedance / tencent / alibaba / feishu / moka
│  ├─ render.py      # 无头浏览器渲染兜底（Moka 加密接口）
│  ├─ classify.py    # 规则分类：职能族、级别、技能、年限、薪资区间
│  ├─ llm.py         # DeepSeek 客户端 + token 账本 + 预算刹车
│  ├─ analyze.py     # 对比分析 → 周报（可降级为纯统计）
│  ├─ db.py          # SQLite：岗位、上下线状态、运行记录
│  ├─ collect.py     # 采集入口
│  └─ export.py      # 导出前端 JSON（列表 + 聚合指标 + 按公司拆分的详情）
├─ deploy/           # 服务器部署件：Caddyfile / systemd 单元 / install.sh / refresh.sh
├─ site/             # 静态站点（无框架、无 CDN 依赖）
│  ├─ index.html
│  ├─ assets/tokens.css, app.css, app.js
│  └─ data/          # jobs.json / insights.json / meta.json / report.json / details/*.json
├─ data/             # jd.sqlite3 + raw/ 快照 + cost.json 账本
├─ docs/             # 方案、实施报告、部署指南、周报
└─ tools/            # 链路基准、抽样检查、详情补齐
```

## 部署到服务器

```bash
sudo AIJD_DOMAIN=aijd.example.com bash deploy/install.sh
```

完整步骤（买机器、DNS、加固、验收、排错、成本）见 **[docs/03-deploy.md](docs/03-deploy.md)**。

## 后台服务（FastAPI）

除了静态站，还有一套带鉴权、作业调度与指标的后台：

```powershell
.\.venv\Scripts\python -m uvicorn server.main:app --host 127.0.0.1 --port 8788 --reload
# http://127.0.0.1:8788/admin/  （登录密码见 .env 的 AIJD_ADMIN_PASSWORD）
```

```
server/
├─ main.py      FastAPI 应用：路由、中间件、探针、指标、静态页挂载
├─ auth.py      PBKDF2 密码、HMAC 签名 Cookie、CSRF、机器令牌
├─ runner.py    刷新作业：单飞锁、心跳、僵尸恢复、子进程日志流
├─ store.py     只读查询层（overview / runs / cost / sources health）
├─ metrics.py   Prometheus 文本输出（计数器 + 仪表）
└─ static/      控制台页面（复用主站 tokens.css）
```

能力：登录鉴权、运行历史、LLM 成本台账、源健康、日志实时 tail、一键触发、强制重置、`/healthz` `/readyz` `/api/metrics`。

测试 16 个用例（`pytest tests -q`，约 1 秒），CI 见 `.github/workflows/ci.yml`，容器编排见 `docker-compose.yml`。
设计与取舍详见 **[docs/04-backend.md](docs/04-backend.md)**。

![控制台](docs/shots/17-admin.png)

## 关键机制

- **每轮全量快照**：抓取结果先落到 `data/raw/{company}/{时间戳}.json`（保留全部正文），再解析入库。分类规则改版时可离线重放；适配器改版则需重新抓取。
- **身份与变更**：主键 `(公司, job_id)`，正文哈希判断是否变更；本轮未出现的岗位标记为已关闭（缺席判定），`first_seen / last_seen` 是「招聘速度」指标的基础。
- **分类是规则加权**：标题权重 10、正文每族最多计 6 分，避免长正文淹没标题信号；不依赖 LLM，可离线复算、零成本、可解释。
- **前端静态化**：列表一次加载（约 10 MB），岗位全文按公司拆成 `details/{slug}.json`，点开详情才拉取。
- **出口分流**：国内域名直连，境外走本地代理，连续失败自动降级直连。

## 三个必须知道的坑

1. **飞书招聘（ATSX）按 UA 里的操作系统做筛选**：Windows UA 一律 405，`Macintosh` UA 才放行。见 `config.USER_AGENT_MAC`。
2. **阿里招聘的 CSRF 是「双提交 Cookie」**：先 GET 首页拿 `XSRF-TOKEN`，再把它放进 `X-XSRF-TOKEN` 头 POST `/position/search`。见 `sources.fetch_alibaba`。
3. **Moka 系（DeepSeek / Kimi）接口是加密的**：`POST /api/outer/ats-apply/website/jobs` 返回 `{"data":"<密文>","necromancer":"<nonce>"}`，没有可直接读的 JSON。因此改为**无头浏览器渲染 DOM**（`pipeline/render.py`）：列表页每天渲染一次并缓存，岗位详情首次出现时按需渲染（每轮上限 `MAX_DETAILS_PER_RUN`，默认 40 个），结果落 `data/details_cache/`。

## 合规

只访问公开接口、低频（同域 ≥ 0.35 s）、页面只展示摘要并回链原文、不整篇转载、不采集招聘者个人信息。仅供个人求职与研究使用。

## 设计系统

前端没有框架，但有一层明确的 token：

```
site/assets/tokens.css   ← 唯一色彩/字号/间距/圆角/阴影/动效来源
site/assets/app.css      ← 组件层，只允许 var(--token)
```

| 类别 | 关键 token |
|---|---|
| 颜色 | `--neutral-25…900`（暖灰）、`--brand-50…800`（橙）、语义色 `--success/warning/danger`，组件用别名 `--bg-surface / --text-secondary / --border-subtle` |
| 字号 | `--text-2xs 11px` 到 `--text-5xl 44px`，行高 `--leading-tight/snug/normal` |
| 间距 | 4pt 网格 `--space-1…24` |
| 圆角 | `--radius-xs 4 / sm 6 / md 10 / lg 14 / full` |
| 阴影 | `--shadow-xs/sm/md/lg`，只用中性色低透明度 |
| 动效 | `--duration-fast 120ms / base 180ms / slow 320ms` + `--ease-out` |

用色原则：**橙色只做强调**——章节序号、选中筛选项、数据条、链接，不做大面积填充。按钮默认是「描边 + 墨色文字」，hover 才透出品牌色；唯一的实心元素是详情页的「前往官网投递」。

## 定制

- 换公司：改 `pipeline/config.py` 的 `COMPANIES`（Ashby/Greenhouse 只需 `board`）。
- 扩技能词典：改 `SKILLS`（正则 + 显示名），重建索引后即生效。
- 换指标：`pipeline/export.py` 的聚合段，前端只消费 `insights.json` 的字段。

## 开发与测试

```bash
make dev      # venv + 运行/开发依赖
make lint     # ruff check（CI 同款规则）
make test     # pytest
make cov      # 覆盖率报告（CI 门槛 45%，当前 65%）
```

当前 **88 个用例**，覆盖：

| 模块 | 测什么 |
|---|---|
| `test_classify.py` | 职能族判定（标题优先、文案岗不误判）、级别顺序、技能抽取上限、年限与薪资解析 |
| `test_db.py` | 插入 / 幂等 / 内容变更检测 / 缺席关闭 / 复现重开 |
| `test_analyze.py` | 首轮基线回退到 `published_at`、`first_seen` 口径、关闭统计、周报模板 |
| `test_runner.py` | 心跳租约、僵尸判定、重置、日志 tail、状态原子写 |
| `test_api.py` | 鉴权、CSRF、限流隔离、作业并发与终态、指标与探针 |
| `test_request_id.py` | 白名单校验、清洗、非法 ID 重置 |
| `test_export.py` / `test_net.py` | 城市归一、交错取样、直连/代理路由、浏览器探测 |

`pipeline/sources.py` 是纯网络适配器（每个函数都要打外部站点），不在覆盖率口径内，靠采集时的人工抽检。

## 版本管理

**只版本化代码与文档**，`data/` 与 `site/data/`（约 180 MB 的 SQLite、原始快照、导出 JSON）在 `.gitignore` 中排除——它们可由 `.\refresh.ps1` 完全重建，且每天都会变。

```powershell
git log --oneline          # 查看提交
git status                 # 查看改动（数据目录不会出现在这里）
```

