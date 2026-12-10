# 后台服务与 DevOps 实践

> 这是"带后端"的版本：一个有状态、有鉴权、有作业调度、有指标的常驻服务。
> 目标不是炫技，而是把互联网后端里最常被问到的那几件事，用一个小系统跑通。

---

## 1. 结构

```
                    ┌──────────────────────────────┐
  浏览器 ──HTTPS──▶ │ Caddy（TLS/反代/静态站）        │
                    └───────┬──────────────┬───────┘
                            │ /api/* /admin│ /  (静态文件)
                            ▼              ▼
                    ┌───────────────┐   site/data/*.json
                    │ uvicorn       │
                    │ FastAPI 应用   │◀── SQLite（只读查询）
                    └───────┬───────┘
                            │ POST /api/refresh
                            ▼
                    ┌───────────────┐
                    │ 子进程 runner  │──▶ pipeline.collect / export / analyze
                    └───────┬───────┘
                            ▼
                  data/logs/refresh-*.log（实时 tail）
```

四层职责：

| 层 | 做什么 | 不做什么 |
|---|---|---|
| Caddy | TLS、静态文件、反代 | 不碰业务逻辑 |
| FastAPI | 鉴权、查询、触发作业、指标 | 不在请求里跑采集（会超时） |
| runner | 串步骤、落日志、单飞、心跳 | 不解析业务数据 |
| pipeline | 采集 / 导出 / 分析 | 不关心 HTTP |

## 2. 鉴权：三件套

1. **密码哈希**：`PBKDF2-HMAC-SHA256`，26 万轮，随机盐（`server/auth.py`）。
   - 配置方式：`AIJD_ADMIN_PASSWORD`（明文，启动时比较）或 `AIJD_ADMIN_PASSWORD_HASH`（推荐，用 `python -c "from server.auth import hash_password;print(hash_password('你的密码'))"` 生成）。
2. **会话 Cookie**：`base64(payload).base64(HMAC-SHA256(secret, payload))`，HttpOnly + SameSite=Lax + 12h 过期。没有引 JWT 库，是为了看清"签名 cookie"本质。
3. **CSRF**：所有写操作要求请求头 `X-Requested-With: fetch`（跨站表单无法伪造），叠加 SameSite=Lax 双保险。

给脚本/CI 用：请求头 `X-Admin-Token: $AIJD_API_TOKEN`（不需要 Cookie）。

**登录限流**：同 IP 每分钟 5 次，超了 429，并计入 `aijd_login_failures_total`。

## 3. 作业模型：单飞 + 心跳 + 僵尸恢复

一个"刷新"不是同步请求，而是一个后台作业：

```
POST /api/refresh  → 202 {job_id}   （立刻返回，不阻塞）
GET  /api/refresh  → 状态 + 日志尾部（前端 2s 轮询）
```

- **单飞**：`data/refresh_state.json` 里 `status=running` 时，第二次 POST 返回 **409**。
- **心跳**：作业线程每 20s 更新 `heartbeat`（原子写：tmp → rename）。
- **僵尸检测**：`running` 但心跳超过 90s → 视为进程被杀，允许重新提交。
- **逃生口**：`POST /api/refresh/reset` 把卡死状态标记为 `interrupted`（页面上的「强制重置」按钮）。

这一套不是过度设计——本地开发时我就真实踩到了：pytest 触发的作业把状态留在 `running`，之后每次提交都 409。心跳和逃生口就是为这种场景准备的。

**子进程而不是线程内调用**：崩溃隔离、退出码可追踪、日志天然分离。代价是要处理编码（见下）。

## 4. 观测：三个探针 + 一组指标

| 端点 | 用途 | 语义 |
|---|---|---|
| `GET /healthz` | 存活探针 | 进程活着就 200，不碰磁盘 |
| `GET /readyz` | 就绪探针 | 数据库、导出文件、鉴权配置都可用才 200 |
| `GET /api/metrics` | Prometheus 文本 | 请求数、耗时、刷新次数、登录失败、在招数、LLM 花费 |
| `X-Request-ID` | 链路追踪 | 每个响应都带，日志里同字段 |

访问日志是 JSON 行，直接 `docker logs | jq` 或喂给 Loki。指标没引第三方库，因为"指标就是带标签的计数器"这件事值得自己写一遍。

### 4.1 双 ID 隔离（信任边界）

公网客户端可以伪造任何请求头，所以不能把它传来的 ID 当成日志主键——否则可以伪造/覆盖别人的链路、注入换行污染日志、甚至制造缓存键冲突。

```
公网客户端 ──X-Request-ID（不可信）──▶ Caddy 网关
                                        │ ① 记录外部 ID 供对账
                                        │ ② 用 {http.request.uuid} 覆盖 X-Request-ID
                                        ▼
                                    后端：只接受白名单格式的内部 ID
```

| 位置 | 处理 | 代码 |
|---|---|---|
| 网关 | `header_up X-Client-Request-ID {http.request.header.X-Request-ID}` 保留外部 ID；`header_up X-Request-ID {http.request.uuid}` 覆盖为内部 ID | `deploy/Caddyfile.site` |
| 后端 | 内部 ID 走白名单 `^[A-Za-z0-9_-]{8,64}$`；不合法则**重置**（不 400） | `server/request_id.py` |
| 日志 | 主键用内部 ID；外部 ID 清洗后作为独立字段 `client_rid=` 落盘 | `server/main.py:44` |
| 作业 | 作业有自己的 `rid`，注入子进程环境变量 `AIJD_RID`，日志首行 `# rid=...` | `server/runner.py` |

**为什么非法 ID 是重置而不是拒绝**：请求本身合法，不该因为一个可选的追踪头返回 400——那会把"可观测性"变成"可用性风险"。只有在**内部服务间**调用时，才适合对格式错误直接报错（那是契约问题）。

## 5. 接口清单

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/healthz` `/readyz` | 探针（免鉴权） |
| POST | `/api/auth/login` | 密码登录，下发 Cookie |
| POST | `/api/auth/logout` | 清 Cookie |
| GET | `/api/session` | 当前身份 |
| GET | `/api/overview` | 岗位数、上次运行、成本、数据新鲜度 |
| GET | `/api/runs?limit=` | 运行历史（含失败源） |
| GET | `/api/cost` | token 账本（按用途拆分） |
| GET | `/api/sources/health` | 最近 N 次里各源失败次数 |
| GET | `/api/jobs/{id}` | 单条岗位（后台排查用） |
| POST | `/api/refresh` | 触发作业 `{steps, llm}` |
| GET | `/api/refresh` | 状态 + 日志 tail |
| POST | `/api/refresh/reset` | 僵尸任务重置 |
| GET | `/api/metrics` | Prometheus |

交互式文档在 `/api/docs`（FastAPI 自带 Swagger）。

## 6. 跑起来

**本地**

```powershell
.\venv\Scripts\python -m uvicorn server.main:app --host 127.0.0.1 --port 8788 --reload
# 打开 http://127.0.0.1:8788/admin/
```

本地调试想跳过登录：`AIJD_DEV_NO_AUTH=1`（**仅本机回环地址生效**，生产绝不可开）。

**Docker**

```bash
cp .env.example .env      # 填 AIJD_ADMIN_PASSWORD / AIJD_SECRET / DEEPSEEK_API_KEY
docker compose up -d --build
docker compose logs -f api
```

compose 里有三个服务：`api`（uvicorn）、`cron`（每小时检查、超 26h 未刷新就触发）、`caddy`（TLS + 静态站 + 反代）。

**测试**

```bash
python -m pytest tests -q      # 16 个用例，1 秒跑完
```

CI 在 `.github/workflows/ci.yml`：byte-compile → pytest → import 冒烟 → docker build。

## 7. 生产前必须改的四项

| 项 | 默认 | 必须 |
|---|---|---|
| `AIJD_ADMIN_PASSWORD` | 无 | 设强密码，或改用 `AIJD_ADMIN_PASSWORD_HASH` |
| `AIJD_SECRET` | 由密码派生 | 设独立随机串（`openssl rand -hex 32`） |
| `AIJD_API_TOKEN` | 空 | 设随机串，或保持空并只用 Cookie |
| `AIJD_DEV_NO_AUTH` | 未设置 | **绝不设置** |

另外：`AIJD_COOKIE_SECURE=1`（HTTPS 下）、Caddy 已配 `X-Content-Type-Options` 等响应头、容器只把 `api` 绑到 `127.0.0.1`。

## 8. 这套代码对应哪些后端/DevOps 知识点

| 你会在哪看到 | 知识点 |
|---|---|
| `server/auth.py` | 密码哈希（PBKDF2/盐/轮数）、签名 Cookie、CSRF、恒定时间比较 |
| `server/main.py` 中间件 | 请求 ID、结构化日志、耗时统计、安全响应头 |
| `server/runner.py` | 单飞、心跳、僵尸恢复、子进程与退出码、日志流式读取、编码问题 |
| `server/metrics.py` | 指标类型（counter/gauge）、Prometheus 文本格式、标签基数 |
| `server/store.py` | 只读查询层、连接超时、N+1 与聚合下推 |
| `Dockerfile` / `compose` | 多阶段构建思路、健康检查、卷挂载、服务依赖顺序 |
| `deploy/` | systemd timer、Caddy 反代、原子部署（rsync --delete） |
| `.github/workflows` | CI 分层（测试 → 构建）、缓存、分支保护 |

## 9. 已知取舍

- **状态在文件里**：`refresh_state.json` 单文件 + 心跳，够用且零依赖；多副本部署时要换成 Redis/DB 锁。
- **日志 tail 每次读文件**：上限 500 行，量大时应改成 SSE 或 Loki。
- **SQLite 单写者**：采集写、API 读，WAL 未开；并发再高要换 Postgres。
- **导出仍是批处理**：16k 岗位全量重算约 1 分钟，写入 `site/data` 后才可见；真要实时得改成增量物化。
- **没有多用户/审计**：单管理员场景，登录成功只记一行日志。
