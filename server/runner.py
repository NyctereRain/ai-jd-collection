# -*- coding: utf-8 -*-
"""刷新任务：把采集/导出/分析串成一次可观测的后台作业。

关键点（也是这套后端的核心教学点）：
- 单飞（single-flight）：同一时刻只允许一个作业，避免两个 cron + 手点撞车；
- 状态落盘：进程重启后仍能回答「上次跑到哪了」；
- 输出落日志文件：HTTP 只读尾部 N 行，不把大日志塞进内存；
- 用子进程而不是线程内 import：崩溃隔离，失败码可追踪。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from . import settings

STATE_FILE = settings.DATA / "refresh_state.json"
LOG_DIR = settings.LOG_DIR
_lock = threading.Lock()

STEPS = {
    "collect": ["-m", "pipeline.collect"],
    "export": ["-m", "pipeline.export"],
    "analyze": ["-m", "pipeline.analyze", "--days", "7"],
}


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


HEARTBEAT_STALE_S = 90           # 心跳超过这个时长视为僵尸任务


def _ts(iso: str | None) -> float:
    if not iso:
        return 0.0
    try:
        return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


STATEFILE_LOCK = threading.Lock()


def _write_state(state: dict) -> None:
    """原子写 + 互斥：心跳线程与主线程会并发写，tmp 文件名必须唯一。"""
    settings.DATA.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state, ensure_ascii=False, indent=1)
    with STATEFILE_LOCK:
        tmp = STATE_FILE.with_suffix(f".{uuid.uuid4().hex[:6]}.tmp")
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(STATE_FILE)


def read_state() -> dict:
    if not STATE_FILE.exists():
        return {"status": "idle", "steps": [], "started_at": None, "heartbeat": None,
                "finished_at": None, "exit_code": None, "log": None, "job_id": None}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"status": "unknown", "steps": []}


def tail(lines: int = 200) -> list[str]:
    state = read_state()
    log = state.get("log")
    if not log or not Path(log).exists():
        return []
    with open(log, "r", encoding="utf-8", errors="replace") as f:
        return f.readlines()[-lines:]


def is_running() -> bool:
    """状态是 running 且心跳新鲜才算真的在跑。

    否则说明进程被杀 / 机器重启，属于僵尸任务，应当允许重新提交。
    """
    state = read_state()
    if state.get("status") != "running":
        return False
    hb = _ts(state.get("heartbeat") or state.get("started_at"))
    return (dt.datetime.now(dt.timezone.utc).timestamp() - hb) < HEARTBEAT_STALE_S


def reset(reason: str = "manual reset") -> dict:
    """操作员逃生口：把卡住的 running 状态标记为 interrupted，允许重新提交。"""
    state = read_state()
    if state.get("status") == "running" and is_running():
        raise RuntimeError("任务确实在运行，不能重置；如需中止请先停服务")
    state.update({"status": "interrupted", "step": None, "finished_at": _now(),
                  "exit_code": -1, "note": reason})
    _write_state(state)
    return state


def start(steps: list[str], *, use_llm: bool = True) -> dict:
    steps = [s for s in steps if s in STEPS] or ["collect", "export", "analyze"]
    with _lock:
        if is_running():
            raise RuntimeError("已有刷新任务在运行")
        job_id = uuid.uuid4().hex[:8]
        job_rid = uuid.uuid4().hex                       # 作业级 trace id，注入子进程
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_path = LOG_DIR / f"refresh-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}-{job_id}.log"
        state = {"status": "running", "job_id": job_id, "rid": job_rid, "steps": steps,
                 "step": steps[0], "started_at": _now(), "heartbeat": _now(),
                 "finished_at": None, "exit_code": None, "log": str(log_path),
                 "use_llm": use_llm}
        _write_state(state)
    threading.Thread(target=_run, args=(state,), daemon=True, name=f"refresh-{job_id}").start()
    return state


def _run(state: dict) -> None:
    log_path = Path(state["log"])
    exit_code = 0
    job_rid = state.get("rid") or "-"
    stop_beat = threading.Event()

    def heartbeat() -> None:
        while not stop_beat.wait(20):
            try:
                state["heartbeat"] = _now()
                _write_state(state)
            except Exception as e:                       # noqa: BLE001
                print(f"[runner] heartbeat error: {e}")   # 不能让心跳线程静默退出

    beat = threading.Thread(target=heartbeat, daemon=True)
    beat.start()
    try:
        with log_path.open("w", encoding="utf-8") as log:
            log.write(f"# rid={job_rid} job={state['job_id']} steps={','.join(state['steps'])}\n")
            for step in state["steps"]:
                state["step"] = step
                _write_state(state)
                cmd = [sys.executable, "-u", *STEPS[step]]      # -u：让日志实时流出
                if step == "analyze" and not state.get("use_llm", True):
                    cmd.append("--no-llm")
                log.write(f"\n$ {' '.join(cmd)}\n")
                log.flush()
                # 子进程默认用系统编码（Windows 上是 GBK），显式指定 UTF-8，
                # 否则中文日志会被按 UTF-8 解码成乱码。
                env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1",
                       "AIJD_RID": job_rid}
                proc = subprocess.Popen(cmd, cwd=str(settings.ROOT), stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True,
                                        encoding="utf-8", errors="replace", env=env)
                assert proc.stdout is not None
                for line in proc.stdout:
                    log.write(line)
                code = proc.wait()
                log.write(f"[exit {code}]\n")
                log.flush()
                if code != 0:
                    exit_code = code
                    break                          # 采集失败就不往下走，避免导出半截数据
        state["status"] = "success" if exit_code == 0 else "failed"
    except Exception as e:                          # noqa: BLE001
        exit_code = 1
        state["status"] = "failed"
        with log_path.open("a", encoding="utf-8") as log:
            log.write(f"\n[runner error] {type(e).__name__}: {e}\n")
    finally:
        stop_beat.set()
        state["exit_code"] = exit_code
        state["finished_at"] = _now()
        state["step"] = None
        state["heartbeat"] = _now()
        _write_state(state)
