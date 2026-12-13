# AI JD Collection

采集头部 AI 公司的公开招聘信息，解析成职能、级别、技能、地域，产出一个可筛选的静态站点和一个 FastAPI 控制台。

**线上站点**：https://amegou.com · **数据**：19 家公司、1.6 万条在招岗位（每日更新）

## 快速开始

```bash
make dev          # 建 venv + 装依赖
make refresh      # 采集 → 导出 → 分析（约 5–10 分钟）
make assets       # 从 amegou.com 仓库同步设计系统`nmake serve        # 工具站 http://127.0.0.1:8787/
make api          # 控制台 http://127.0.0.1:8788/admin/
```

## 目录

```
pipeline/   采集（7 类 ATS 适配器）、分类、导出、分析
server/     FastAPI 控制台：鉴权、作业调度、指标
web/        招聘工具站（aijd.amegou.com 根）+ 导出的数据（/data/）
deploy/     systemd / Caddy / docker 部署件
docs/       设计、部署、后台说明
```

个人主页、博客与设计系统在独立仓库 [amegou.com](https://github.com/NyctereRain/amegou.com)（Cloudflare Pages）。
本仓库只负责工具站 **aijd.amegou.com** 与控制台 **admin.amegou.com**（均在 VPS）。

## 开发

```bash
make lint     # ruff
make test     # pytest（88 个用例）
make cov      # 覆盖率（当前 65%）
```

## 文档

| 文档 | 内容 |
|---|---|
| [docs/01-feasibility-and-plan.md](docs/01-feasibility-and-plan.md) | 数据源实测与架构选型 |
| [docs/02-implementation-report.md](docs/02-implementation-report.md) | 实现记录与取舍 |
| [docs/03-deploy.md](docs/03-deploy.md) | 服务器部署 |
| [docs/04-backend.md](docs/04-backend.md) | 后台设计（鉴权 / 作业 / 观测） |
| [AGENTS.md](AGENTS.md) | 给 AI agent 的上手说明 |

## License

MIT
