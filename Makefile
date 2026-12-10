# 常用命令入口（Windows 上请用 PowerShell 等价命令）
PY ?= python3
VENV ?= .venv
BIN := $(VENV)/bin

.PHONY: help install dev test lint export refresh api serve docker

help:
	@echo "install  : 建 venv 并安装依赖"
	@echo "api      : 本地起后台服务 http://127.0.0.1:8788"
	@echo "serve    : 本地起静态站 http://127.0.0.1:8787"
	@echo "refresh  : 采集 + 导出 + 分析"
	@echo "export   : 只导出前端 JSON"
	@echo "test     : 跑 API 测试"
	@echo "docker   : 构建并启动 compose"

install:
	$(PY) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -r requirements.txt

api:
	$(BIN)/uvicorn server.main:app --host 127.0.0.1 --port 8788 --reload

serve:
	$(PY) -m http.server 8787 --bind 127.0.0.1 --directory site

export:
	$(PY) -m pipeline.export

refresh:
	$(PY) -m pipeline.collect && $(PY) -m pipeline.export && $(PY) -m pipeline.analyze --days 7

test:
	$(BIN)/python -m pytest tests -q

docker:
	docker compose up -d --build
