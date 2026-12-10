# -*- coding: utf-8 -*-
"""后台服务配置：全部来自环境变量 / .env，不在代码里写死任何密钥。"""
from __future__ import annotations

import os

from pipeline import config as pipeline_config   # 触发 .env 载入

ROOT = pipeline_config.ROOT
DATA = pipeline_config.DATA_DIR
SITE = pipeline_config.SITE_DIR
LOG_DIR = DATA / "logs"

ADMIN_PASSWORD = os.environ.get("AIJD_ADMIN_PASSWORD", "")
ADMIN_PASSWORD_HASH = os.environ.get("AIJD_ADMIN_PASSWORD_HASH", "")
SECRET = os.environ.get("AIJD_SECRET", "")
SESSION_TTL = int(os.environ.get("AIJD_SESSION_TTL", "43200"))       # 12h
API_TOKEN = os.environ.get("AIJD_API_TOKEN", "")                     # 给 curl / CI 用
COOKIE_SECURE = os.environ.get("AIJD_COOKIE_SECURE", "auto")          # auto|1|0
ALLOWED_HOSTS = os.environ.get("AIJD_ALLOWED_HOSTS", "")              # 逗号分隔
LOGIN_RATE = int(os.environ.get("AIJD_LOGIN_RATE", "5"))              # 次 / 分钟 / IP
# 仅本地开发用：跳过登录。绝不可在生产开启。
DEV_NO_AUTH = os.environ.get("AIJD_DEV_NO_AUTH") == "1"


def session_secret() -> bytes:
    """优先用 AIJD_SECRET；否则退回密码派生，并在启动日志里警告。"""
    if SECRET:
        return SECRET.encode()
    seed = (ADMIN_PASSWORD_HASH or ADMIN_PASSWORD or "dev-only-secret").encode()
    return b"aijd-derived-" + seed
