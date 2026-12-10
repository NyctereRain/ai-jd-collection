# -*- coding: utf-8 -*-
"""pytest 共享配置：必须在导入 server 之前设置环境变量。"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("AIJD_ADMIN_PASSWORD", "test-pass-123")
os.environ.setdefault("AIJD_SECRET", "test-secret-do-not-use")
os.environ.setdefault("AIJD_API_TOKEN", "test-api-token")
os.environ.setdefault("AIJD_LOGIN_RATE", "5")
os.environ.pop("AIJD_DEV_NO_AUTH", None)          # 测试必须走真实鉴权


@pytest.fixture(autouse=True)
def isolated_runtime(monkeypatch):
    """每个用例都强制鉴权 + 清空登录限流计数，避免用例互相污染。"""
    from server import main as server_main
    from server import settings as server_settings

    monkeypatch.setattr(server_settings, "DEV_NO_AUTH", False)
    server_main._attempts.clear()
    yield
    server_main._attempts.clear()
