# -*- coding: utf-8 -*-
"""SQLite 存储：原始岗位、上下线状态、每次采集的运行记录。"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
  slug TEXT PRIMARY KEY, name TEXT, cn TEXT, region TEXT, segment TEXT,
  source TEXT, board TEXT, careers TEXT
);
CREATE TABLE IF NOT EXISTS postings (
  id TEXT PRIMARY KEY,
  company_slug TEXT NOT NULL, source TEXT, job_id TEXT,
  title TEXT, department TEXT, locations TEXT, workplace TEXT, employment_type TEXT,
  url TEXT, description TEXT, requirement TEXT, published_at TEXT,
  first_seen TEXT, last_seen TEXT, content_hash TEXT, status TEXT DEFAULT 'open',
  closed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_postings_company ON postings(company_slug);
CREATE INDEX IF NOT EXISTS idx_postings_status ON postings(status);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at TEXT, finished_at TEXT, stats TEXT
);
"""


@contextmanager
def connect():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def content_hash(job: dict) -> str:
    raw = "|".join(str(job.get(k, "")) for k in
                   ("title", "department", "description", "requirement", "locations"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def sync_companies() -> None:
    with connect() as conn:
        for c in config.COMPANIES:
            conn.execute(
                "INSERT INTO companies(slug,name,cn,region,segment,source,board,careers) "
                "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(slug) DO UPDATE SET "
                "name=excluded.name, cn=excluded.cn, region=excluded.region, segment=excluded.segment, "
                "source=excluded.source, board=excluded.board, careers=excluded.careers",
                (c["slug"], c["name"], c["cn"], c["region"], c["segment"],
                 c["source"], c["board"], c["careers"]))


def upsert_jobs(jobs: list[dict], now: str) -> tuple[int, int]:
    """返回 (新增数, 变更数)。"""
    new = changed = 0
    with connect() as conn:
        for j in jobs:
            pid = f"{j['company_slug']}:{j['job_id']}"
            h = content_hash(j)
            row = conn.execute("SELECT content_hash, status FROM postings WHERE id=?", (pid,)).fetchone()
            locs = json.dumps(j.get("locations") or [], ensure_ascii=False)
            if row is None:
                conn.execute(
                    "INSERT INTO postings(id,company_slug,source,job_id,title,department,locations,"
                    "workplace,employment_type,url,description,requirement,published_at,"
                    "first_seen,last_seen,content_hash,status) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'open')",
                    (pid, j["company_slug"], j.get("source"), j.get("job_id"), j.get("title"),
                     j.get("department"), locs, j.get("workplace"), j.get("employment_type"),
                     j.get("url"), j.get("description"), j.get("requirement"),
                     j.get("published_at"), now, now, h))
                new += 1
            else:
                if row["content_hash"] != h:
                    changed += 1
                    conn.execute(
                        "UPDATE postings SET title=?,department=?,locations=?,workplace=?,"
                        "employment_type=?,url=?,description=?,requirement=?,published_at=?,"
                        "last_seen=?,content_hash=?,status='open',closed_at=NULL WHERE id=?",
                        (j.get("title"), j.get("department"), locs, j.get("workplace"),
                         j.get("employment_type"), j.get("url"), j.get("description"),
                         j.get("requirement"), j.get("published_at"), now, h, pid))
                else:
                    conn.execute("UPDATE postings SET last_seen=?,status='open',closed_at=NULL WHERE id=?",
                                 (now, pid))
    return new, changed


def close_missing(company_slug: str, seen_ids: set[str], now: str) -> int:
    """本轮未出现的岗位标记为关闭（缺席判定）。"""
    closed = 0
    with connect() as conn:
        rows = conn.execute(
            "SELECT id FROM postings WHERE company_slug=? AND status='open'", (company_slug,)).fetchall()
        for r in rows:
            if r["id"] not in seen_ids:
                conn.execute("UPDATE postings SET status='closed',closed_at=? WHERE id=?", (now, r["id"]))
                closed += 1
    return closed


def record_run(started: str, finished: str, stats: dict) -> None:
    with connect() as conn:
        conn.execute("INSERT INTO runs(started_at,finished_at,stats) VALUES(?,?,?)",
                     (started, finished, json.dumps(stats, ensure_ascii=False)))


def open_postings() -> list[dict]:
    return _postings("WHERE p.status='open'")


def all_postings() -> list[dict]:
    return _postings("")


def _postings(where: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT p.*, c.cn, c.name, c.region, c.segment FROM postings p "
            "JOIN companies c ON c.slug = p.company_slug " + where).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["locations"] = json.loads(d.get("locations") or "[]")
        out.append(d)
    return out
