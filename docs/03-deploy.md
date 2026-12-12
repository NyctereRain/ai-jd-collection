# 部署指南：香港 VPS 全托管

> 目标形态：一台香港/新加坡的小机器，每天 08:30 自动采集 → 分析 → 发布，Caddy 提供 HTTPS。
> 预估：¥24–60/月（机器）+ ¥70–120/年（域名，可选）+ LLM 每周不到 ¥2。

---

## 0. 为什么是「VPS + Caddy」而不是 Serverless

| 需求 | VPS | Cloudflare Pages + Actions |
|---|---|---|
| 访问字节/腾讯/阿里/飞书 | 香港直连，RTT 30–60ms | runner 在美西，慢且偶发失败 |
| 无头渲染 Moka（46 个岗位 × 35s） | 本地 4 路并发，9 分钟 | 单 job 超时风险高 |
| 每天定时 | systemd timer，可控 | cron 会延迟 10–30 分钟，仓库 60 天无提交会停 |
| SQLite 持久化 | 本地磁盘 + 备份 | 无状态，需外部存储 |

静态站点本身很适合 CDN，所以后续可以「VPS 出数据 + Cloudflare 前置」叠加，但第一版没必要。

## 1. 买机器

- **腾讯云轻量应用服务器 · 香港**：2C2G / 30Mbps / 60GB，约 ¥24/月（常有新用户活动）
- **Vultr / DigitalOcean · Singapore**：$6/月（1C1G 不够，选 2GB）
- 系统：**Ubuntu 24.04 LTS**

规格红线：**内存 ≥ 2GB**。无头 Chromium 渲染 Moka 详情页时单进程可占 300–600MB，1GB 机器会 OOM。

## 2. 域名与 DNS（可选但建议）

1. 买域名（`.com` 约 ¥70–120/年），任意注册商。
2. 添加一条 A 记录：`amegou.com → 服务器公网 IP`。
3. **香港/新加坡机器不需要 ICP 备案**；若以后迁到大陆机房，必须备案（7–20 工作日）。

不想买域名也能跑：直接用 `http://IP`，但没有 HTTPS，且浏览器会提示不安全。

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

## 5. 填 API Key

```bash
sudo nano /etc/aijd.env          # 填 DEEPSEEK_API_KEY 与预算
sudo systemctl start aijd-refresh
```

没有 key 也能跑：`pipeline.analyze` 会自动降级为规则统计版周报，成本 ¥0。

## 6. 验收清单

```bash
systemctl list-timers aijd-refresh.timer    # 下一轮时间
tail -50 /var/log/aijd/refresh.log          # 各源条数与失败
curl -sI https://amegou.com | head    # 200 + 证书
sqlite3 data/jd.sqlite3 "select count(*) from postings where status='open'"
ls backups/                                 # 每天一份
```

打开站点，检查：岗位数 > 1.5 万、`数据源` 一节 19 行、详情抽屉能拉到正文。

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
