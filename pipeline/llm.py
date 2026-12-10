# -*- coding: utf-8 -*-
"""DeepSeek 客户端：OpenAI 兼容协议 + token 账本 + 月度预算刹车。

设计原则：
- 没有 key 时不报错，返回 None，让调用方降级到纯规则；
- 每次调用都记账（data/cost.json），超预算直接拒绝，避免脚本 bug 烧钱；
- 只用标准库，服务器上不需要额外依赖。
"""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

from . import config, net

API_BASE = os.environ.get("DEEPSEEK_BASE", "https://api.deepseek.com")
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
# 单价（元 / 百万 token），以官网为准；用于账本估算，不参与计费
PRICE_IN = float(os.environ.get("DEEPSEEK_PRICE_IN", "2.0"))
PRICE_OUT = float(os.environ.get("DEEPSEEK_PRICE_OUT", "8.0"))
BUDGET_CNY = float(os.environ.get("AIJD_BUDGET_CNY", "50"))

LEDGER = config.DATA_DIR / "cost.json"
LEDGER_JSONL = config.DATA_DIR / "cost.jsonl"


class BudgetExceeded(RuntimeError):
    pass


def api_key() -> str:
    return os.environ.get("DEEPSEEK_API_KEY", "").strip()


def available() -> bool:
    return bool(api_key())


def _empty_ledger() -> dict:
    return {"month": dt.date.today().strftime("%Y-%m"), "calls": 0,
            "input_tokens": 0, "output_tokens": 0, "cost_cny": 0.0,
            "budget_cny": BUDGET_CNY, "updated_at": "", "by_purpose": {}, "recent": []}


def ledger() -> dict:
    if not LEDGER.exists():
        return _empty_ledger()
    data = json.loads(LEDGER.read_text(encoding="utf-8"))
    month = dt.date.today().strftime("%Y-%m")
    if data.get("month") != month:                 # 跨月自动清零
        return _empty_ledger()
    return data


def spent_this_month() -> float:
    return float(ledger().get("cost_cny", 0))


def _record(purpose: str, usage: dict) -> dict:
    tin = int(usage.get("prompt_tokens") or 0)
    tout = int(usage.get("completion_tokens") or 0)
    cost = tin / 1e6 * PRICE_IN + tout / 1e6 * PRICE_OUT

    led = ledger()
    led["calls"] += 1
    led["input_tokens"] += tin
    led["output_tokens"] += tout
    led["cost_cny"] = round(led["cost_cny"] + cost, 4)
    led["budget_cny"] = BUDGET_CNY
    led["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    bucket = led["by_purpose"].setdefault(purpose, {"calls": 0, "input_tokens": 0,
                                                    "output_tokens": 0, "cost_cny": 0.0})
    bucket["calls"] += 1
    bucket["input_tokens"] += tin
    bucket["output_tokens"] += tout
    bucket["cost_cny"] = round(bucket["cost_cny"] + cost, 4)
    led["recent"] = (led.get("recent") or [])[-19:] + [
        {"at": led["updated_at"], "purpose": purpose, "in": tin, "out": tout,
         "cost_cny": round(cost, 4)}]

    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(json.dumps(led, ensure_ascii=False, indent=1), encoding="utf-8")
    with LEDGER_JSONL.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": led["updated_at"], "purpose": purpose, "model": MODEL,
                            "in": tin, "out": tout, "cost_cny": round(cost, 6)},
                           ensure_ascii=False) + "\n")
    return led


def chat(messages: list[dict], *, purpose: str = "generic", temperature: float = 0.3,
         json_mode: bool = False, max_tokens: int = 2000, timeout: int = 120) -> str | None:
    """返回文本；无 key 或超预算时返回 None（由调用方降级）。"""
    if not available():
        return None
    led = ledger()
    if led["cost_cny"] >= BUDGET_CNY:
        raise BudgetExceeded(f"本月已花 ¥{led['cost_cny']:.2f}，达到预算上限 ¥{BUDGET_CNY:.0f}")

    payload = {"model": MODEL, "messages": messages, "temperature": temperature,
               "max_tokens": max_tokens, "stream": False}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    body = net.request(
        f"{API_BASE}/chat/completions", method="POST",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key()}", "Content-Type": "application/json",
                 "Accept": "application/json"},
        timeout=timeout, retries=2)
    data = json.loads(body.decode("utf-8", "replace"))
    _record(purpose, data.get("usage") or {})
    return (data.get("choices") or [{}])[0].get("message", {}).get("content", "")


def chat_json(messages: list[dict], *, purpose: str = "json", max_tokens: int = 2000) -> dict | None:
    txt = chat(messages, purpose=purpose, json_mode=True, max_tokens=max_tokens)
    if not txt:
        return None
    txt = txt.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        return None
