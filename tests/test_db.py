"""SQLite 层的单元测试：插入/变更检测/缺席关闭。

用 tmp_path 覆盖 config.DB_PATH，避免碰真实数据库。
"""
import json

import pytest

from pipeline import config, db


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.sync_companies()
    return tmp_path


def make_job(**over):
    job = {
        "company_slug": "openai", "source": "ashby", "job_id": "job-1",
        "title": "Software Engineer", "department": "Engineering",
        "locations": ["San Francisco"], "workplace": "Hybrid", "employment_type": "FullTime",
        "url": "https://example.com/1", "description": "Build things.",
        "requirement": "", "published_at": "2026-12-01T00:00:00+00:00",
    }
    job.update(over)
    return job


def test_upsert_inserts_new_job(isolated_db):
    new, changed = db.upsert_jobs([make_job()], "2026-12-10T00:00:00+00:00")
    assert (new, changed) == (1, 0)
    assert len(db.open_postings()) == 1


def test_upsert_is_idempotent(isolated_db):
    now = "2026-12-10T00:00:00+00:00"
    db.upsert_jobs([make_job()], now)
    new, changed = db.upsert_jobs([make_job()], now)
    assert (new, changed) == (0, 0)


def test_upsert_detects_content_change(isolated_db):
    db.upsert_jobs([make_job()], "2026-12-10T00:00:00+00:00")
    new, changed = db.upsert_jobs(
        [make_job(description="Build different things.")], "2026-12-11T00:00:00+00:00")
    assert (new, changed) == (0, 1)


def test_close_missing_marks_status(isolated_db):
    db.upsert_jobs([make_job(job_id="a"), make_job(job_id="b")], "2026-12-10T00:00:00+00:00")
    closed = db.close_missing("openai", {"openai:a"}, "2026-12-11T00:00:00+00:00")
    assert closed == 1
    all_rows = db.all_postings()
    status = {r["job_id"]: r["status"] for r in all_rows}
    assert status == {"a": "open", "b": "closed"}


def test_reappearing_job_reopens(isolated_db):
    db.upsert_jobs([make_job()], "2026-12-10T00:00:00+00:00")
    db.close_missing("openai", set(), "2026-12-11T00:00:00+00:00")
    assert db.open_postings() == []
    db.upsert_jobs([make_job()], "2026-12-12T00:00:00+00:00")
    rows = db.open_postings()
    assert len(rows) == 1 and rows[0]["status"] == "open"


def test_content_hash_ignores_volatile_fields():
    base = make_job()
    same = make_job(published_at="2027-01-01T00:00:00+00:00", url="https://other")
    diff = make_job(title="Staff Engineer")
    assert db.content_hash(base) == db.content_hash(same)
    assert db.content_hash(base) != db.content_hash(diff)


def test_record_run_is_queryable(isolated_db):
    db.record_run("2026-12-10T00:00:00+00:00", "2026-12-10T00:01:00+00:00",
                  {"new": 3, "sources": [{"slug": "openai", "ok": True}]})
    with db.connect() as conn:
        rows = conn.execute("SELECT started_at, stats FROM runs").fetchall()
    assert len(rows) == 1
    assert json.loads(rows[0]["stats"])["new"] == 3
