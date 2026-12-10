"""刷新作业状态机：租约过期、重置、日志读取。"""
import json
import time

import pytest

from server import runner


@pytest.fixture
def state_file(tmp_path, monkeypatch):
    f = tmp_path / "refresh_state.json"
    monkeypatch.setattr(runner, "STATE_FILE", f)
    return f


def write_state(f, **over):
    state = {"status": "running", "job_id": "abc", "steps": ["export"], "step": "export",
             "started_at": "2026-12-10T00:00:00+00:00",
             "heartbeat": "2026-12-10T00:00:00+00:00", "finished_at": None,
             "exit_code": None, "log": None}
    state.update(over)
    f.write_text(json.dumps(state), encoding="utf-8")


def iso(seconds_ago: int) -> str:
    import datetime as dt
    return (dt.datetime.now(dt.UTC) - dt.timedelta(seconds=seconds_ago)).isoformat(timespec="seconds")


def test_idle_when_no_state_file(state_file):
    assert runner.read_state()["status"] == "idle"
    assert runner.is_running() is False


def test_fresh_heartbeat_counts_as_running(state_file):
    write_state(state_file, heartbeat=iso(10), started_at=iso(60))
    assert runner.is_running() is True


def test_stale_heartbeat_is_not_running(state_file):
    write_state(state_file, heartbeat=iso(runner.HEARTBEAT_STALE_S + 30),
                started_at=iso(runner.HEARTBEAT_STALE_S + 60))
    assert runner.is_running() is False


def test_finished_job_is_not_running(state_file):
    write_state(state_file, status="success", heartbeat=iso(5))
    assert runner.is_running() is False


def test_corrupt_state_is_tolerated(state_file):
    state_file.write_text("{not json", encoding="utf-8")
    assert runner.read_state()["status"] == "unknown"
    assert runner.is_running() is False


def test_reset_marks_interrupted(state_file):
    write_state(state_file, heartbeat=iso(9999), started_at=iso(9999))
    out = runner.reset("test")
    assert out["status"] == "interrupted"
    assert runner.read_state()["status"] == "interrupted"


def test_reset_refuses_when_really_running(state_file):
    write_state(state_file, heartbeat=iso(1))
    with pytest.raises(RuntimeError):
        runner.reset("test")


def test_tail_reads_last_lines(state_file, tmp_path):
    log = tmp_path / "run.log"
    log.write_text("line1\nline2\nline3\n", encoding="utf-8")
    write_state(state_file, status="success", log=str(log))
    assert runner.tail(2) == ["line2\n", "line3\n"]


def test_write_state_is_atomic_and_valid(state_file):
    runner._write_state({"status": "running", "job_id": "x"})
    data = json.loads(state_file.read_text(encoding="utf-8"))
    assert data["job_id"] == "x"
    # 不应残留临时文件
    assert not list(state_file.parent.glob("*.tmp"))
    time.sleep(0)  # 保持与其他用例的时序一致
