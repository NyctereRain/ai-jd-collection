# AGENTS.md

给零上下文的 AI agent / 新协作者：读完这一页就能改代码、跑验证、提 PR。

## 这是什么

一个只读公开数据的小型数据管道 + 两个前端：

- **个人主页**：`site/index.html`，域名根，展示作品与简介
- **招聘观察工具**：`site/jd/`（`/jd/`），可筛选的市场统计页，无构建步骤
- **控制台**：FastAPI 后台（`server/`），看运行历史、触发采集、查 LLM 成本

数据源是各公司官方 ATS 的公开接口，不抓第三方平台，不绕过登录。

## 三条数据链路

```
① 采集  pipeline/collect.py
   适配器(ashby/greenhouse/bytedance/tencent/alibaba/feishu/moka)
   → data/raw/{slug}/{时间}.json（快照）
   → data/jd.sqlite3（postings 表，含 first_seen / last_seen / status）

② 导出  pipeline/export.py
   SQLite → 逐条 enrich（职能/级别/技能/年限/薪资）
   → site/data/jobs.json（列表）+ insights.json（聚合）+ details/{slug}.json（详情）

③ 分析  pipeline/analyze.py
   增量对比 → docs/reports/report-*.md + site/data/report.json
   （有 DEEPSEEK_API_KEY 时生成叙述版，否则规则模板）
```

页面只读 `site/data/*.json`；后台只读 SQLite，写操作仅"触发一次刷新作业"。

## 命令

```bash
make dev       # venv + 运行/开发依赖
make lint      # ruff（CI 同款）
make test      # pytest，88 个用例，约 2 秒
make cov       # 覆盖率，门槛 45%，当前 65%
make refresh   # 采集 + 导出 + 分析
make serve     # 静态站 :8787
make api       # 控制台 :8788
```

单步：`python -m pipeline.collect [slug...]` / `python -m pipeline.export` / `python -m pipeline.analyze --days 7 [--no-llm]`

## 目录职责

| 路径 | 职责 | 改动风险 |
|---|---|---|
| `pipeline/sources.py` | 7 类 ATS 适配器，输出统一 dict | 高：字段/mock 需同步 |
| `pipeline/classify.py` | 职能族/级别/技能/年限/薪资的规则判定 | 中：改词表要跑 `tools/sample.py` 抽查 |
| `pipeline/export.py` | 聚合指标 + 前端 JSON | 中：字段被 `jd/jd.js` 消费 |
| `pipeline/db.py` | 上线下判定（缺席即关闭） | 高：决定趋势数据 |
| `server/runner.py` | 刷新作业：单飞锁、心跳、僵尸恢复 | 高：有状态机测试 |
| `server/auth.py` | PBKDF2 + 签名 Cookie + CSRF | 高：改动必须过 `test_api.py` |
| `site/index.html` | 个人主页（域名根） | 低 |
| `site/jd/` | 招聘工具页（/jd/）：HTML + jd.css + jd.js | 中 |
| `site/assets/` | **共用设计系统**：tokens / base / components / fonts | 高：影响所有页面 |
| `tests/` | 88 个用例，CI 门禁 | — |

## 设计系统（改样式先看这里）

```
site/assets/
├─ tokens.css      唯一变量来源：色板、字体、间距、圆角、动效
├─ base.css        reset + 排版层级（.display / .h2 / .prose / .lede）
├─ components.css  跨页组件（.c-nav / .c-btn / .c-panel / .c-table / .c-tag）
├─ base.js         滚动渐显 + 年份
├─ fonts/          自托管 Fraunces / Newsreader / Jost（OFL）
└─ home.css        仅个人主页的布局
site/jd/jd.css     仅招聘页的布局
```

规则：

- 新页面只引 `tokens → base → components`，再写自己的 `page.css`；不要在页面 CSS 里写死颜色/字号。
- 组件类一律 `c-` 前缀；页面布局类用页面前缀（如 `jd-`）。
- `tokens.css` 末尾有一段「兼容层」，是给后台控制台（`server/static/admin.css`）保留的旧变量名——新代码不要用。
- 字体是 Latin subset，中文走系统字体回退（serif → 宋体，sans → 苹方/雅黑），不要为此再引第三方字体 CDN。

## 五个必须知道的坑

1. **飞书招聘（ATSX）按 UA 操作系统筛选**：Windows UA 一律 405，必须用 `config.USER_AGENT_MAC`。
2. **阿里招聘是双提交 Cookie CSRF**：先 GET 首页取 `XSRF-TOKEN`，再放进 `X-XSRF-TOKEN` 头 POST。
3. **Moka 接口返回密文**（`{"data":"<密文>","necromancer":"<nonce>"}`）：DeepSeek/Kimi 只能走 `pipeline/render.py` 的无头浏览器渲染，单页约 35 秒。
4. **出口分流**：`config.DIRECT_HOSTS` 命中直连，其余走 `config.PROXY`（默认 `127.0.0.1:10809`），连续失败自动降级。
5. **数据不进 git**：`data/`、`site/data/` 已 gitignore。`first_seen` 是唯一不可再生字段，改 schema 前先备份。

## 约定

- **不要加入个人化功能**：页面只呈现市场统计，不做"匹配度""转型建议"。
- **不新增运行时依赖**：pipeline 只用标准库；server 只允许 fastapi + uvicorn。
- 提交前必须：`make lint && make test`；涉及前端时手动看一眼 `make serve`。
- 提交信息用 `feat:` / `fix:` / `refactor:` / `docs:` / `chore:` 前缀。
- `data/`、`.env`、`.venv/` 永远不要 `git add`。

## 常见改动

| 想做什么 | 改哪里 |
|---|---|
| 加一家公司 | `config.COMPANIES`（Ashby/Greenhouse 只需 `board`）；新 ATS 要加适配器 |
| 加一个技能词 | `config.SKILLS`（正则 + 显示名），然后 `make refresh` |
| 改分类规则 | `pipeline/classify.py` 的 `FAMILY_RULES`，跑 `python tools/sample.py 1` 抽查 |
| 加一个统计指标 | `pipeline/export.py` 聚合段 + `site/jd/jd.js` 渲染 |
| 改招聘页结构 | `site/jd/index.html` + `jd.css` + `jd.js`，只引 `assets/` 里的设计系统 |
| 加一个新页面 | 复制 `site/jd/` 的引用顺序（fonts → tokens → base → components → page.css），放 `site/<name>/` |

## 提交流程

`main` 有分支保护：必须走 PR，CI（lint + test 3.11/3.12）通过才能合并。
