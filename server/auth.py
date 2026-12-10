# -*- coding: utf-8 -*-
"""鉴权：密码校验（PBKDF2）+ 签名会话 Cookie + CSRF 校验。

刻意不用 JWT 库：会话就是一个「HMAC 签名的 JSON」，方便看清 cookie 认证的本质。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from fastapi import HTTPException, Request

from . import settings

COOKIE_NAME = "aijd_session"
PBKDF2_ROUNDS = 260_000


# ---------------------------------------------------------------- 密码
def hash_password(password: str, *, rounds: int = PBKDF2_ROUNDS) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return f"pbkdf2_sha256${rounds}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt_hex, hash_hex = stored.split("$")
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds))
    return hmac.compare_digest(dk.hex(), hash_hex)


def check_credentials(password: str) -> bool:
    if settings.ADMIN_PASSWORD_HASH:
        return verify_password(password, settings.ADMIN_PASSWORD_HASH)
    if settings.ADMIN_PASSWORD:
        return hmac.compare_digest(password, settings.ADMIN_PASSWORD)
    return False


def auth_configured() -> bool:
    return bool(settings.ADMIN_PASSWORD or settings.ADMIN_PASSWORD_HASH)


# ---------------------------------------------------------------- 会话
def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign_session(subject: str = "admin", ttl: int | None = None) -> str:
    now = int(time.time())
    payload = {"sub": subject, "iat": now, "exp": now + (ttl or settings.SESSION_TTL)}
    body = _b64e(json.dumps(payload, separators=(",", ":")).encode())
    sig = hmac.new(settings.session_secret(), body.encode(), hashlib.sha256).digest()
    return f"{body}.{_b64e(sig)}"


def read_session(token: str | None) -> dict | None:
    if not token or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    expect = hmac.new(settings.session_secret(), body.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(expect, _b64d(sig)):
        return None
    try:
        payload = json.loads(_b64d(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if int(payload.get("exp", 0)) < time.time():
        return None
    return payload


# ---------------------------------------------------------------- 依赖
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def current_admin(request: Request) -> dict:
    """FastAPI 依赖：校验 Cookie 会话或 X-Admin-Token，并对写操作做 CSRF 校验。

    CSRF 校验必须放在最前面：它是"请求形状"检查，与"你是谁"无关。
    否则任何提前 return 的旁路（如开发后门）都会顺带把 CSRF 一起跳过。
    """
    if request.method not in SAFE_METHODS:
        if request.headers.get("x-requested-with", "") != "fetch":
            raise HTTPException(status_code=403, detail="缺少 CSRF 头 X-Requested-With")

    if settings.DEV_NO_AUTH and request.client and request.client.host in {"127.0.0.1", "::1"}:
        return {"sub": "dev", "via": "dev-no-auth"}          # 仅本地开发

    token = request.cookies.get(COOKIE_NAME)
    payload = read_session(token)
    if payload:
        user = {"sub": payload.get("sub", "admin"), "via": "cookie"}
    else:
        header = request.headers.get("x-admin-token", "")
        if settings.API_TOKEN and header and hmac.compare_digest(header, settings.API_TOKEN):
            user = {"sub": "token", "via": "token"}
        else:
            raise HTTPException(status_code=401, detail="未登录")

    return user
