# 常用命令入口（Windows 上请用 PowerShell 等价命令）
PY ?= python3
VENV ?= .venv
BIN := $(VENV)/bin

.PHONY: help install dev test lint cov export refresh api serve assets docker

help:
	@echo "install  : 建 venv 并安装运行依赖"
	@echo "dev      : 安装开发依赖（pytest / ruff）"
	@echo "assets   : 从 ../amegou.com 同步设计系统到 web/assets"
	@echo "lint     : ruff 静态检查"
	@echo "test     : 跑测试"
	@echo "cov      : 跑测试并输出覆盖率"
	@echo "api      : 本地起后台服务 http://127.0.0.1:8788"
	@echo "serve    : 本地起静态站 http://127.0.0.1:8787/jd/"
	@echo "refresh  : 采集 + 导出 + 分析"
	@echo "docker   : 构建并启动 compose"

install:
	$(PY) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -r requirements.txt

dev: install
	$(BIN)/pip install -r requirements-dev.txt

lint:
	$(BIN)/ruff check .

test:
	$(BIN)/python -m pytest -q

cov:
	$(BIN)/python -m pytest --cov --cov-report=term-missing

export:
	$(PY) -m pipeline.export

refresh:
	$(PY) -m pipeline.collect && $(PY) -m pipeline.export && $(PY) -m pipeline.analyze --days 7

api:
	$(BIN)/uvicorn server.main:app --host 127.0.0.1 --port 8788 --reload

serve:
	$(PY) -m http.server 8787 --bind 127.0.0.1 --directory web

# 设计系统由 amegou.com 仓库维护，本地开发时同步一份（web/assets 已 gitignore）
assets:
	@test -d ../amegou.com/assets || { echo "找不到 ../amegou.com/assets，先 clone 那个仓库"; exit 1; }
	rsync -a --delete ../amegou.com/assets/ web/assets/

docker:
	docker compose up -d --build
