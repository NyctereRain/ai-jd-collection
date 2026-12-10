# 实施报告：AI JD Collection v1

> 2026-12-10 · 首版交付记录（采集 → 分类 → 分析 → Web）

## 1. 交付物

| 交付 | 位置 |
|---|---|
| 本机站点 | `http://127.0.0.1:8787` （`.\serve.ps1` 启动） |
| 采集管道 | `pipeline/`（6 类适配器 + 规则分类 + SQLite） |
| 数据 | `data/jd.sqlite3`（16,399 条）、`data/raw/`（每轮快照） |
| 前端 | `site/`（纯静态，无框架/CDN 依赖） |
| 一键更新 | `.\refresh.ps1` |

## 2. 数据接入矩阵（全部实测可用）

| 公司 | 接口 | 鉴权 | 关键字段 | 坑 |
|---|---|---|---|---|
| OpenAI 等 9 家 | `api.ashbyhq.com/posting-api/job-board/{board}` | 无 | `descriptionPlain` 纯文本、`publishedAt` | 无 |
| Anthropic 等 3 家 | `boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` | 无 | HTML 正文、`first_published`、薪资区间 | **content 是转义过的 HTML**，必须先 `unescape` 再剥标签 |
| 字节跳动 | `POST jobs.bytedance.com/api/v1/search/job/posts` | 无 | `description`+`requirement` 纯文本、`publish_time`(ms) | **UA 必须是 macOS**，Windows UA 返回 405 |
| 腾讯 | `GET careers.tencent.com/tencentcareer/api/post/Query` | 无 | `Responsibility`/`Requirement`、`Count` | 分页 `pageIndex/pageSize` |
| 阿里巴巴 | `POST talent.alibaba.com/position/search` | 双提交 Cookie | 全文、`experience{from,to}` | 先 GET 首页取 `XSRF-TOKEN`，再放 `X-XSRF-TOKEN` 头 |
| MiniMax | `vrfi1sk8a0.jobs.feishu.cn/api/v1/search/job/posts` | 无 | 同 ATSX | 租户 ID 不是公司名 |
| 智谱 GLM | `zhipu-ai.jobs.feishu.cn/api/v1/search/job/posts` | 无 | 同上 | 官网 careers 只是飞书报名表，真实岗位在后者的租户站 |
| DeepSeek | `talent.deepseek.com` → Moka `high-flyer/140576` | 无 | 标题/类别/城市/详情正文 | Moka 接口响应加密，只能渲染 DOM；详情页逐个渲染 |
| 月之暗面 Kimi | `app.mokahr.com/apply/moonshot/148506` | 无 | 同上 | 同上 |

## 3. 出口链路实测（用户本地代理 127.0.0.1:10809）

| 目标 | 直连 p50 | 代理 p50 | 成功率 |
|---|---|---|---|
| Ashby（美） | 661 ms | **564 ms** | 25/25 |
| Greenhouse（美） | 570 ms | 664 ms | 25/25 |
| OpenAI | 826 ms（抖动 1668） | **540 ms** | 25/25 |
| 腾讯 | **85 ms** | 87 ms | 25/25 |
| 阿里 | 205 ms | 205 ms | 25/25 |
| 字节 | 1216 ms | 1239 ms | 25/25 |

结论：代理稳定、零失败，对美方站点更快更稳；国内站点直连优势明显。系统采用**分流**：`DIRECT_HOSTS` 命中直连，其余走代理，单源连续失败 2 次自动降级直连。

## 4. 数据规模与结构

- 在招岗位 **16,445**，覆盖 **19** 家公司（美 12 / 中 7），技术族 **8,920**（页面展示），覆盖 **359** 个城市。
- 职能结构（技术族）：应用/产品工程 42.8% · 基础设施 22.6% · 产品设计 14.3% · 算法 12.0% · 数据评测 4.9% · 研究 3.4%。
- 薪资：**768** 个岗位可解析（Anthropic 535、Databricks 402、Harvey 226、Scale 114…），研究/科学中位 $400k、Infra $327k、应用工程 $260k、产品 $210k。
- 近 7 天新增 1,552 条。

## 5. 关键工程决策

1. **规则分类而非 LLM**：标题权重 10、正文每族封顶 6 分。可离线复算、零成本、可解释；LLM 留作后续增量精修（`enrich` 已预留字段）。
2. **页面按市场结构组织**：职能结构、技能 × 职能矩阵、级别分布、城市分布、公司 × 职能矩阵——不对任何特定背景做匹配打分。
3. **列表去偏**：默认视图按公司轮流取样（interleave），首页不会被字节/阿里刷屏。
4. **详情按公司拆分**：列表 10.5 MB、详情 17 家分包按需加载，点开抽屉才拉取。
5. **上下线缺席判定**：本轮未出现即 `closed`，`first_seen/last_seen` 支撑「招聘速度」指标。

## 6. 已知局限

- **Moka 系（DeepSeek / Kimi）需要无头渲染**：单页约 35 秒，列表页每天缓存一次，岗位正文首次出现时并发补齐（`tools/backfill_details.py`，4 路并发约 9 分钟跑完 46 个）。日常增量只有个位数岗位，成本可接受。
- 快照存的是**规范化后的全量字段**（保留全部正文），可重放分类，但适配器改版需重新抓取。
- Kimi / DeepSeek 的「发布时间」Moka 未暴露，页面显示为「发布时间未知」，趋势统计里不计入。
- Google DeepMind / Meta / xAI / Mistral / Cursor 需浏览器或私有签名，暂未覆盖（站点已明示）。
- 中国区 JD 基本不披露薪资；美国样本也不足以分职能比较，因此 **v2 已移除「薪资带」栏目**（单条岗位的薪资仍保留在详情页，仅在有披露时显示）。
- 多城市同一岗位会重复出现（各 ATS 天然如此），暂未合并。

## 7. 下一步（按性价比排序）

1. **定时刷新**：Windows 计划任务每天 09:00 跑 `refresh.ps1`（需要时再加）。
2. **Playwright 兜底**：补 Kimi / DeepMind，成本是常驻浏览器。
3. **LLM 精修**：对 `family_conf < 0.5` 的条目做二次判定 + 生成中文一句话摘要。
4. **语义检索**：用 embedding 替代关键词匹配，支持"找和我做过的项目相似的方向"。
5. **周报**：每周生成「新增/关闭/新团队/技能上升榜」Markdown 并留档。

## 8. 变更记录

- **v2（2026-12-11）**：建立 `tokens.css` 设计令牌层（颜色/字号/间距/圆角/阴影/动效），组件层全量改为引用变量；按钮由实心橙改为「描边 + 墨色」；KPI 由四张卡改为一条分格指标带；岗位卡片去掉彩色侧条与渐变，技能改为圆点分隔；技能榜改为两列；移除「薪资带」栏目。
