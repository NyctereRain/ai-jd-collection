"""离线模拟生产采集与发布的故障场景。"""
import io
import json
import os
import subprocess
import urllib.request
from unittest.mock import Mock

import pytest

from pipeline import collect, config, db, export, render, sources
from server import main


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for key, name in (("DATA_DIR", "data"), ("RAW_DIR", "raw"), ("WEB_DIR", "web"), ("DB_PATH", "jd.db")):
        monkeypatch.setattr(config, key, tmp_path / name)
    monkeypatch.setenv("HOME", str(tmp_path))
    db.sync_companies()


def job(i, slug="openai"):
    return dict(company_slug=slug, job_id=str(i), title="Software Engineer", source="ashby",
                url="https://example.org/jobs", locations=["Seattle"], description="Python")


@pytest.mark.parametrize("items", [[], [job(1), job(2)], [job(1), job(1), job(1), job(1)],
                                   [job(1, "kimi")], [job("None")], [job(1) | {"title": ""}]])
def test_bad_snapshots_leave_all_rows_intact(items):
    db.apply_snapshot("openai", [job(i) for i in range(4)], "before")
    with pytest.raises(ValueError):
        db.apply_snapshot("openai", items, "after")
    rows = db.open_postings()
    assert len(rows) == 4 and all(r["last_seen"] == "before" for r in rows)


def test_small_change_and_rollback(monkeypatch):
    db.apply_snapshot("openai", [job(i) for i in range(4)], "before")
    assert db.apply_snapshot("openai", [job(i) for i in range(1, 5)], "after") == (1, 0, 1)
    monkeypatch.setattr(db, "_close_missing", Mock(side_effect=RuntimeError("db failure")))
    with pytest.raises(RuntimeError):
        db.apply_snapshot("openai", [job(i) for i in range(1, 6)], "later")
    assert {r["job_id"] for r in db.open_postings()} == {"1", "2", "3", "4"}
    assert all(r["first_seen"] == "before" for r in db.open_postings() if r["job_id"] != "4")


def test_partial_failure_alert_and_recovery(monkeypatch, capsys):
    monkeypatch.setitem(sources.FETCHERS, "ashby", lambda co: [job(1)])
    monkeypatch.setitem(sources.FETCHERS, "greenhouse", Mock(side_effect=RuntimeError("private-log")))
    assert collect.main(["openai", "anthropic"]) == 10
    assert "ALERT collect: failed=anthropic" in capsys.readouterr().err
    assert "aijd_collection_failed_sources 1\n" in main.prometheus(None, {}).body.decode()
    export.main()
    meta = (config.WEB_DIR / "data/meta.json").read_text("utf8")
    assert "private-log" not in meta and json.loads(meta)["counts"]["openai"] == 1
    monkeypatch.setitem(sources.FETCHERS, "greenhouse", lambda co: [job(2, "anthropic")])
    assert collect.main(["openai", "anthropic"]) == 0
    assert "aijd_collection_failed_sources 0\n" in main.prometheus(None, {}).body.decode()


def test_all_failed(monkeypatch):
    monkeypatch.setitem(sources.FETCHERS, "ashby", lambda co: [])
    assert collect.main(["openai"]) == 1
    with pytest.raises(RuntimeError):
        export.main()
    assert not config.WEB_DIR.exists()


def test_alibaba_direct_cookie_opener(monkeypatch):
    opener = Mock()
    opener.open.side_effect = [io.BytesIO(b"home"), io.BytesIO(b'{"content":{"totalCount":1,"datas":[]}}')]
    build = Mock(return_value=opener)
    monkeypatch.setattr(urllib.request, "build_opener", build)
    monkeypatch.setattr(config, "PROXY_ENABLED", True)
    with pytest.raises(ValueError, match="分页"):
        sources.fetch_alibaba({"slug": "alibaba"})
    handlers = build.call_args.args
    assert any(isinstance(h, urllib.request.HTTPCookieProcessor) for h in handlers)
    assert [h.proxies for h in handlers if isinstance(h, urllib.request.ProxyHandler)] == [{}]


def test_moka_cache_refresh(monkeypatch):
    dump = Mock(side_effect=["a" * 2100, "b" * 2100])
    monkeypatch.setattr(render, "dump_dom", dump)
    assert render.cached_dump("url", "kimi", "list").startswith("a")
    assert render.cached_dump("url", "kimi", "list").startswith("a")
    os.utime(config.DATA_DIR / "render_cache/kimi/list.html", (1, 1))
    assert render.cached_dump("url", "kimi", "list").startswith("b")
    assert dump.call_count == 2


def test_moka_does_not_erase_details(monkeypatch):
    db.apply_snapshot("kimi", [job(1, "kimi")], "before")
    monkeypatch.setitem(sources.FETCHERS, "moka", lambda co: [job(1, "kimi") | {"description": ""}])
    monkeypatch.setattr(config, "MAX_DETAILS_PER_RUN", 0)
    assert collect.main(["kimi"]) == 0
    assert db.open_postings()[0]["description"] == "Python"


def test_browser_failure(monkeypatch, capsys):
    monkeypatch.setattr(render, "browser_path", lambda: "chromium")
    monkeypatch.setattr(subprocess, "run", Mock(return_value=subprocess.CompletedProcess([], 1, b"", b"error-log")))
    with pytest.raises(RuntimeError, match="退出码 1") as exc:
        render.dump_dom("https://example.org/")
    assert "error-log" not in str(exc.value)
    assert "error-log" in capsys.readouterr().out


def test_linux_browser_discovery(monkeypatch):
    monkeypatch.delenv("AIJD_BROWSER", raising=False)
    monkeypatch.setattr(render, "EDGE_CANDIDATES", [])
    monkeypatch.setattr(render.shutil, "which", lambda name: "/usr/bin/chromium" if name == "chromium" else None)
    assert render.browser_path() == "/usr/bin/chromium"


def test_backup_validation(tmp_path):
    import time

    from tools.check_deploy import backup_status

    assert backup_status(tmp_path, time.time()) == "missing"
    db.apply_snapshot("openai", [job(1)], "before")
    backup = tmp_path / "jd-2026-12-10.sqlite3"
    backup.write_bytes(config.DB_PATH.read_bytes())
    assert backup_status(tmp_path, time.time()) == "ok"
    assert backup_status(tmp_path, time.time() + 27 * 3600) == "stale"


def test_retry_empty_detail(tmp_path, monkeypatch):
    cache = config.DATA_DIR / "details_cache/kimi/1.json"
    cache.parent.mkdir(parents=True)
    cache.write_text('{"text":""}', encoding="utf8")
    monkeypatch.setattr(sources.time, "sleep", lambda _: None)
    monkeypatch.setattr(render, "dump_dom", Mock(side_effect=[RuntimeError(), "html"]))
    monkeypatch.setattr(sources, "_jd_text", lambda *_: "recovered")
    company = {"slug": "kimi", "careers": "https://example.org/"}
    assert not sources.fetch_moka_detail(company, "1", "engineer")
    assert sources.fetch_moka_detail(company, "1", "engineer") == "recovered"
    assert json.loads(cache.read_text("utf8"))["text"] == "recovered"
