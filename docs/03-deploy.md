# 部署指南：VPS + Cloudflare Pages

> 目标形态：`amegou.com`（主页、博客）走 Cloudflare Pages；`aijd.amegou.com`（招聘工具 + 数据）
> 与控制台 `admin.amegou.com` 在 VPS 上，各自独立域名、互不依赖。
> 预估：¥24–60/月（机器）+ ¥70–120/年（域名）+ ¥0（Pages 免费额度）。

---

## 0. 为什么这样分工

| 需求 | VPS 全托管 | 子域名拆分（当前） |
|---|---|---|
| 访问字节/腾讯/阿里/飞书 | 香港直连，RTT 30–60ms | 同上（采集在 VPS） |
| 无头渲染 Moka（每个 ~35s） | 本地并发渲染 | 同上 |
| 每天定时 | systemd timer，可控 | 同上 |
| 个人站可用性 | 与 VPS 同生共死 | Pages 接管，VPS 挂了也照常 |
| 故障隔离 | — | 两个入口互不影响 |
| 运维面 | 一台机器 | 一台机器 + 一个 Pages 项目 |

结论：**个人站交给 Pages，工具与控制台留在 VPS**，用子域名区分，不做路径级反代。

## 1. 买机器

- **腾讯云轻量应用服务器 · 香港**：2C2G / 30Mbps / 60GB，约 ¥24/月（常有新用户活动）
- **Vultr / DigitalOcean · Singapore**：$6/月（1C1G 不够，选 2GB）
- 系统：**Ubuntu 24.04 LTS**

规格红线：**内存 ≥ 2GB**。无头 Chromium 渲染 Moka 详情页时单进程可占 300–600MB，1GB 机器会 OOM。

## 2. 域名与 DNS

一共三条记录，全部在 Cloudflare 里配：

| 主机名 | 类型 | 指向 | 用途 |
|---|---|---|---|
| `amegou.com` | CNAME | `xxx.pages.dev`（Pages 自动创建） | 主页、博客 |
| `aijd.amegou.com` | A | VPS 公网 IP | 招聘工具整站 + `/data` |
| `admin.amegou.com` | A | VPS 公网 IP | 控制台（IP 白名单） |

- `aijd` / `admin` 建议**先关掉橙云（DNS only）**，让 Caddy 用 HTTP-01 自动签证书；确认稳定后可以再考虑改成橙云 + Origin Certificate + WAF。
- **香港/新加坡机器不需要 ICP 备案**；迁到大陆机房才需要（7–20 工作日）。
- 80 端口必须开着：ACME 验证要用。

## 3. 基础加固（5 分钟）

```bash
# 新建普通用户，禁用 root 登录
adduser aijd && usermod -aG sudo aijd
sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin no/' /etc/ssh/sshd_config
systemctl restart ssh

# 防火墙：只开 22 / 80 / 443
ufw allow 22,80,443/tcp && ufw --force enable

# 时间同步（时间错了会让 first_seen / 定时任务失真）
timedatectl set-timezone Asia/Shanghai && timedatectl set-ntp true
```

## 4. 拉代码并安装

两个仓库都要：`ai-jd-collection` 提供招聘页与控制台，`amegou.com` 提供设计系统（主页与博客本身部署在 Cloudflare Pages，不需要上服务器）。

```bash
sudo mkdir -p /opt && cd /opt
sudo git clone https://github.com/NyctereRain/ai-jd-collection.git
sudo git clone https://github.com/NyctereRain/amegou.com.git

cd ai-jd-collection
sudo AIJD_DOMAIN=amegou.com bash deploy/install.sh
```

`install.sh` 会把 `/opt/amegou.com/assets` 同步到 `web/assets`，之后每次刷新也会自动同步。

`install.sh` 会依次完成：装 chromium/sqlite3/caddy → 建服务用户 → venv → 写 `/etc/aijd.env` → 装 systemd 单元 → 配 Caddy → 立刻跑一次首轮采集。

## 5. 配置密钥与白名单

`install.sh` 会自动生成 `AIJD_SECRET`，但下面三项要你填：

```bash
sudo nano /etc/aijd.env
```

```ini
AIJD_ADMIN_ALLOW=你的公网IP/32     # 控制台白名单，默认是全拒
AIJD_ADMIN_PASSWORD=你的登录密码
DEEPSEEK_API_KEY=sk-...            # 可选，不填则周报走规则模板
```

```bash
sudo systemctl restart aijd-api
```

## 6. 验收清单

```bash
# 工具站
curl -sI https://aijd.amegou.com/ | head -3                 # 200 + 证书
curl -s https://aijd.amegou.com/data/insights.json | head -c 120
curl -s -o /dev/null -w '%{http_code}\n' https://aijd.amegou.com/api/overview   # 404（API 不在这个域）

# 控制台只对白名单 IP 开放
curl -s -o /dev/null -w '%{http_code}\n' https://admin.amegou.com/healthz      # 200（你的 IP）／403（其他 IP）

# 个人站
curl -sI https://amegou.com/ | head -3                      # 200，由 Pages 提供
```

```bash
systemctl list-timers aijd-refresh.timer    # 下一轮时间
tail -50 /var/log/aijd/refresh.log          # 各源条数与失败
sqlite3 data/jd.sqlite3 "select count(*) from postings where status='open'"
ls backups/                                 # 每天一份
```

打开 `https://aijd.amegou.com/`，检查：岗位数 > 1.5 万、`数据源` 一节 19 行、详情抽屉能拉到正文。

## 7. 日常维护

| 事项 | 命令 |
|---|---|
| 手动跑一次 | `sudo systemctl start aijd-refresh` |
| 看失败原因 | `grep '!!' /var/log/aijd/refresh.log` |
| 改预算 | 编辑 `/etc/aijd.env` 的 `AIJD_BUDGET_CNY` |
| 恢复备份 | `cp backups/jd-YYYY-MM-DD.sqlite3 data/jd.sqlite3` |
| 更新代码 | `cd /opt/ai-jd-collection && sudo git pull && sudo systemctl restart aijd-refresh.timer` |

**备份**：`refresh.sh` 每天用 `sqlite3 .backup` 生成一份，保留 30 天。`data/jd.sqlite3` 里的 `first_seen` 不可再生——**丢了趋势就断了**，建议每周把 `backups/` 同步到本地一次。

## 8. 常见问题

**① 字节/腾讯/阿里全部失败**
香港机器访问这些站通常没问题；若机房线路差，可在 `/etc/aijd.env` 里配 `HTTPS_PROXY` 走你已有的代理。先在服务器上验证：`curl -s -o /dev/null -w '%{http_code} %{time_total}\n' https://careers.tencent.com`。

**② Moka 渲染失败或 OOM**
`AIJD_MAX_DETAILS=0` 让采集只抓列表，详情攒到晚上单独跑：`python -m tools.backfill_details 2`。或把机器升到 4GB。

**③ 找不到浏览器**
默认探测 Edge/Chrome 路径，服务器上是 chromium：在 `/etc/aijd.env` 设 `AIJD_BROWSER=/usr/bin/chromium`。

**④ 定时任务没跑**
`systemctl status aijd-refresh.timer` 看是否 active；`Persistent=true` 保证关机错过的任务在开机后补跑一次。

**⑤ 大陆访问慢**
香港普通 BGP 线路晚高峰会抖。两个办法：换 CN2 GIA 线路的机器，或把 `web/` 上传到 Cloudflare Pages / 对象存储 + CDN，VPS 只负责出数据。

## 9. 成本实测（按当前规模）

| 项目 | 用量 | 费用 |
|---|---|---|
| 采集 | 19 家，约 65 次 HTTP + 46 次渲染 | ¥0 |
| 周报分析 | 1 次调用，约 1 万 token | **¥0.02** |
| 低置信度精修（可选） | 200 条/周，约 40 万 token | **¥0.5–2 / 周** |
| 机器 | 2C2G 香港 | ¥24–60 / 月 |
| 域名 | .com | ¥70–120 / 年 |

月度预算刹车：`AIJD_BUDGET_CNY` 到顶后 LLM 步骤直接跳过，采集与页面不受影响。

## 10. 采集保护、告警与只读巡检

在 VPS 仓库根目录执行 `sudo -u aijd .venv/bin/python tools/check_deploy.py`。如使用自定义发布目录，在命令中给 Python 设置 `PUBLISH_DIR`。脚本检查 timer 是否启用和运行、API 服务状态、最近采集及发布时间、失败来源，并对最新日备份执行只读 SQLite quick_check，检查是否含有 first_seen。返回非零时，查看上述输出和 /var/log/aijd/refresh.log。此检查不能代替异机恢复演练。

单个来源在一个 SQLite 事务内更新。以下情况保留该公司此前的全部岗位并报错：

- 空列表、无效岗位 ID、公司不匹配、标题为空。
- 原有在招岗位中至少一半在新列表中消失，包括总量不变但 ID 大量更换的情况。
- 阿里招聘返回的行数低于声明的总量与采集上限两者中的较小值。

遇到真实的大规模下架时，先核对官网和 data/raw 中相邻两次快照，备份数据库后再人工复核处置。定时任务不会自动放宽门槛。

| 采集退出码 | 定时刷新行为 |
|---|---|
| 0 | 正常导出、分析、发布及备份 |
| 10 | 部分源失败，继续发布其他来源并保留旧岗位，备份后仍返回 10，便于 systemd 报告异常 |
| 其他非零 | 全部失败或进程异常，停止本次发布，沿用已有站点和备份 |

后台手动任务继续沿用任一步骤失败就停止的策略。详细错误保留在本地数据库和日志，公开 meta.json 只给出通用错误说明。最近一次手动采集也会影响最近运行指标。

Prometheus 可从已有受保护的 /api/metrics 抓取指标。将 deploy/alerts.yml 加入已有 Prometheus 的 rule_files 后，用 promtool check rules 校验再加载。失败源持续 5 分钟或最近采集距今超过 26 小时、指标缺失持续 10 分钟时触发对应告警。外部消息送达需要已有 Alertmanager 接收器和路由。不要将后台指标接口直接公开。

DeepSeek 和 Kimi 共用无头浏览器。设置 AIJD_BROWSER 时请指定服务用户可执行的文件。定时任务优先使用该用户的可写主目录存放临时浏览器配置，主目录不可写时回退到临时目录。日志中的 [browser] 行记录退出码、输出长度和截短的标准错误。列表缓存默认每个 UTC 自然日更新一次，已成功写入的岗位正文可复用。
