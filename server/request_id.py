# -*- coding: utf-8 -*-
"""请求 ID：双 ID 隔离。

信任模型（对应"网关边界的双 ID"）：

    公网客户端 ──X-Request-ID(不可信)──▶ Caddy（网关）
                                          │ ① 记录外部 ID，供对账
                                          │ ② 生成内部 ID（UUID），覆盖转发
                                          ▼
                                     后端 ──只接受"合法格式"的内部 ID

- 外部 ID：只在网关日志里出现，绝不作为后端日志的主键（防注入 / 防链路污染）。
- 内部 ID：由网关或应用生成，格式白名单（字母数字下划线中划线，8–64 字节）。
- 后端若收到非法 ID：**重置**而不是报错——请求本身是合法的，不该因为一个头部 400。
"""
from __future__ import annotations

import re
import uuid

# 白名单：字母 / 数字 / 中划线 / 下划线，8–64 字节。UUID(36) 与 hex(32) 都在范围内。
RID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
MAX_LEN = 64


def new_rid() -> str:
    return uuid.uuid4().hex          # 32 位 hex，无需转义，日志里好 grep


def is_valid(value: str | None) -> bool:
    return bool(value) and RID_RE.fullmatch(value or "") is not None


def sanitize(value: str | None, limit: int = MAX_LEN) -> str:
    """把任意输入压成可安全写入日志的字符串（去掉一切非白名单字符并截断）。"""
    if not value:
        return ""
    return re.sub(r"[^A-Za-z0-9_-]", "", value)[:limit]


def ensure(incoming: str | None) -> tuple[str, str]:
    """返回 (最终使用的 rid, 来源)。

    来源：upstream（上游网关下发的合法 ID）/ generated（自己生成）。
    """
    if is_valid(incoming):
        return incoming, "upstream"
    return new_rid(), "generated"
