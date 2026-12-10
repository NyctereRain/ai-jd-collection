"""对比分析的单元测试：首轮基线回退、统计口径、模板输出。"""
import datetime as dt

import pytest

from pipeline import analyze, config, db


def iso(days_ago: float = 0) -> str:
    return (dt.datetime.now(dt.UTC) - dt.timedelta(days=days_ago)).isoformat(timespec="seconds")


def make_job(job_id: str, published_days_ago: float, family_hint: str = "Software Engineer"):
    return {
        "company_slug": "openai", "source": "ashby", "job_id": job_id,
        "title": family_hint, "department": "Engineering",
        "locations": ["San Francisco"], "workplace": "Hybrid", "employment_type": "FullTime",
        "url": f"https://example.com/{job_id}",
        "description": "Python and Kubernetes. LLM agent systems.",
        "requirement": "", "published_at": iso(published_days_ago),
    }


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "analyze.sqlite3")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.sync_companies()
    return tmp_path


def test_first_run_falls_back_to_publish_date(isolated_db):
    """所有 first_seen 都是今天时，应改用 published_at 统计，避免"新增=全量"。"""
    db.upsert_jobs([
        make_job("a", 1), make_job("b", 2), make_job("c", 30),
    ], iso())
    stats = analyze.build_stats(days=7)
    assert stats["baseline"] is True
    assert stats["new_basis"] == "published_at"
    assert stats["new_count"] == 2
    assert stats["total_open"] == 3


def test_second_run_uses_first_seen(isolated_db):
    """有历史数据后，应回到 first_seen 口径。"""
    db.upsert_jobs([make_job("old", 40)], iso(40))          # 40 天前入库
    db.upsert_jobs([make_job("new1", 1), make_job("new2", 2)], iso())
    stats = analyze.build_stats(days=7)
    assert stats["baseline"] is False
    assert stats["new_basis"] == "first_seen"
    assert stats["new_count"] == 2


def test_closed_count_uses_closed_at(isolated_db):
    db.upsert_jobs([make_job("a", 1), make_job("b", 1)], iso())
    db.close_missing("openai", {"openai:a"}, iso())
    stats = analyze.build_stats(days=7)
    assert stats["closed_count"] == 1
    assert stats["total_open"] == 1


def test_rising_skills_are_relative_to_rest(isolated_db):
    """新岗位里的技能占比应减去存量岗位的占比。"""
    db.upsert_jobs([make_job("old", 40, "Software Engineer")], iso(40))
    db.upsert_jobs([make_job("n1", 1), make_job("n2", 1)], iso())
    stats = analyze.build_stats(days=7)
    names = [s["name"] for s in stats["rising_skills"]]
    assert "Python" in names
    # 新老岗位内容相同 → 差值应接近 0，而不是一个虚高的正数
    python = next(s for s in stats["rising_skills"] if s["name"] == "Python")
    assert abs(python["delta"]) <= 30


def test_template_has_no_personal_advice():
    stats = {
        "new_count": 10, "closed_count": 2, "total_open": 100,
        "by_company": [{"cn": "OpenAI", "new": 5}],
        "by_family": [{"label": "应用 / 产品工程", "new": 4}],
        "rising_skills": [{"name": "LLM", "delta": 3.0}],
        "new_teams": [{"company": "OpenAI", "dept": "Research", "n": 3}],
        "latest": [{"company": "OpenAI", "title": "Research Engineer"}],
    }
    text = analyze.template(stats, days=7)
    assert "市场观察" in text
    assert "给你的建议" not in text
    assert "10" in text and "100" in text
