# 部署指南：VPS + Cloudflare Pages

> 目标形态：静态站（主页、博客、招聘页）走 Cloudflare Pages；VPS 只做采集、数据与源站。
> `amegou.com/jd/` 由 Pages 的 Function 反代到 VPS，用户只看到一个域名。
> 预估：¥24–60/月（机器）+ ¥70–120/年（域名）+ ¥0（Pages 免费额度）。

---

## 0. 为什么是「VPS + Pages」这种混合形态

| 需求 | VPS 全托管 | Pages 在前 + VPS 出数据 |
|---|---|---|
| 访问字节/腾讯/阿里/飞书 | 香港直连，RTT 30–60ms | 同上（采集仍在 VPS） |
| 无头渲染 Moka（每个 ~35s） | 本地并发渲染 | 同上 |
| 每天定时 | systemd timer，可控 | 同上 |
| 静态页抗压 | 单机带宽 | CDN 吸收，VPS 挂了首页照常 |
| 运维面 | 一台机器 | 一台机器 + 一个 Pages 项目 |

结论：**采集必须留在 VPS，静态页交给 Pages**。两者用 Pages Function 的反向代理连起来，域名不变。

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
| `origin.amegou.com` | A | VPS 公网 IP | Pages Function 回源（只放 `/jd/`、`/data/`） |
| `admin.amegou.com` | A | VPS 公网 IP | 控制台（IP 白名单） |

- `origin` / `admin` 建议**先关掉橙云（DNS only）**，让 Caddy 用 HTTP-01 自动签证书；确认稳定后可以再考虑改成橙云 + Origin Certificate。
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

`install.sh` 会自动生成 `AIJD_SECRET` 与 `AIJD_ORIGIN_SECRET`，但下面两项要你填：

```bash
sudo nano /etc/aijd.env
```

```ini
AIJD_ADMIN_ALLOW=你的公网IP/32     # 控制台白名单，默认是全拒
AIJD_ADMIN_PASSWORD=你的登录密码
DEEPSEEK_API_KEY=sk-...            # 可选，不填则周报走规则模板
```

```bash
# 把 AIJD_ORIGIN_SECRET 的值抄到 Cloudflare Pages 的环境变量 ORIGIN_SECRET
sudo grep AIJD_ORIGIN_SECRET /etc/aijd.env
sudo systemctl restart aijd-api
```

## 6. 把 Pages 接上源站

Pages 项目 → Settings → Environment variables：

| 变量 | 值 |
|---|---|
| `ORIGIN` | `https://origin.amegou.com` |
| `ORIGIN_SECRET` | 与 `/etc/aijd.env` 里的 `AIJD_ORIGIN_SECRET` 完全一致 |

改完重新部署一次（Deployments → Retry deployment），让函数拿到新变量。

## 7. 验收清单

```bash
# 源站只放两个前缀，且必须带密钥
curl -s -o /dev/null -w '%{http_code}\n' https://origin.amegou.com/data/jobs.json          # 403
curl -s -o /dev/null -w '%{http_code}\n' -H "X-Origin-Secret: <密钥>" \
     https://origin.amegou.com/data/jobs.json                                              # 200
curl -s -o /dev/null -w '%{http_code}\n' https://origin.amegou.com/api/overview            # 404

# 控制台只对白名单 IP 开放
curl -s -o /dev/null -w '%{http_code}\n' https://admin.amegou.com/healthz                 # 200（你的 IP）／403（其他 IP）

# 全站链路
curl -sI https://amegou.com/jd/ | head -3        # 200，且 X-Proxy-Origin 指向源站
curl -s https://amegou.com/data/insights.json | head -c 120
```

```bash
systemctl list-timers aijd-refresh.timer    # 下一轮时间
tail -50 /var/log/aijd/refresh.log          # 各源条数与失败
sqlite3 data/jd.sqlite3 "select count(*) from postings where status='open'"
ls backups/                                 # 每天一份
```

打开 `https://amegou.com/jd/`，检查：岗位数 > 1.5 万、`数据源` 一节 19 行、详情抽屉能拉到正文。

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
