# -*- coding: utf-8 -*-
"""后台服务 API 测试：鉴权、CSRF、健康检查、指标。"""
from fastapi.testclient import TestClient

from server import auth
from server.main import app

client = TestClient(app)


def test_healthz_open():
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_readyz_reports_checks():
    r = client.get("/readyz")
    assert r.status_code in (200, 503)
    body = r.json()
    assert set(body["checks"]) == {"db", "data_export", "auth_configured"}
    assert body["checks"]["auth_configured"] is True


def test_api_requires_auth():
    for path in ("/api/overview", "/api/runs", "/api/cost", "/api/metrics"):
        assert client.get(path).status_code == 401, path


def test_login_wrong_password():
    r = client.post("/api/auth/login", json={"password": "nope"})
    assert r.status_code == 401
    assert "密码错误" in r.json()["detail"]


def test_login_sets_session_cookie_and_grants_access():
    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"password": "test-pass-123"})
        assert r.status_code == 200
        assert auth.COOKIE_NAME in c.cookies
        r2 = c.get("/api/session")
        assert r2.status_code == 200
        assert r2.json()["user"]["via"] == "cookie"
        assert c.get("/api/overview").status_code == 200


def test_logout_clears_cookie():
    with TestClient(app) as c:
        c.post("/api/auth/login", json={"password": "test-pass-123"})
        c.post("/api/auth/logout")
        assert c.get("/api/session").status_code == 401


def test_session_cookie_tampering_rejected():
    token = auth.sign_session()
    bad = token[:-2] + ("aa" if not token.endswith("aa") else "bb")
    assert auth.read_session(bad) is None
    assert auth.read_session(token)["sub"] == "admin"


def test_expired_session_rejected():
    assert auth.read_session(auth.sign_session(ttl=-10)) is None


def test_token_auth_works():
    r = client.get("/api/overview", headers={"x-admin-token": "test-api-token"})
    assert r.status_code == 200


def test_bad_token_rejected():
    r = client.get("/api/overview", headers={"x-admin-token": "wrong"})
    assert r.status_code == 401


def test_write_requires_csrf_header():
    r = client.post("/api/refresh", json={"steps": ["export"]},
                    headers={"x-admin-token": "test-api-token"})
    assert r.status_code == 403
    assert "CSRF" in r.json()["detail"]


def test_dev_bypass_still_requires_csrf(monkeypatch):
    """开发后门只该绕过"身份"，不该绕过 CSRF。"""
    from server import settings as server_settings
    monkeypatch.setattr(server_settings, "DEV_NO_AUTH", True)
    r = client.post("/api/refresh", json={"steps": ["export"]})
    assert r.status_code == 403
    assert "CSRF" in r.json()["detail"]


def test_refresh_runs_and_rejects_concurrency(monkeypatch):
    """提交任务 → 立刻再提交应 409 → 等完成 → 状态落为终态。

    这里把 export 步骤替换成一个秒退的 stub：单测不该真的跑采集/导出。
    """
    import time

    from server import runner

    monkeypatch.setitem(runner.STEPS, "export", ["-c", "print('stub step ok')"])
    runner.STATE_FILE.unlink(missing_ok=True)          # 用例间隔离
    headers = {"x-admin-token": "test-api-token", "x-requested-with": "fetch"}
    r1 = client.post("/api/refresh", json={"steps": ["export"], "llm": False}, headers=headers)
    assert r1.status_code == 202, r1.text
    r2 = client.post("/api/refresh", json={"steps": ["export"], "llm": False}, headers=headers)
    assert r2.status_code == 409

    deadline = time.time() + 20
    st = {}
    while time.time() < deadline:
        st = client.get("/api/refresh", headers={"x-admin-token": "test-api-token"}).json()
        if st["status"] in ("success", "failed"):
            break
        time.sleep(0.2)
    assert st["status"] == "success", st
    assert st["exit_code"] == 0
    assert any("stub step ok" in line for line in st["tail"])
    runner.STATE_FILE.unlink(missing_ok=True)


def test_reset_requires_csrf():
    r = client.post("/api/refresh/reset", headers={"x-admin-token": "test-api-token"})
    assert r.status_code == 403


def test_metrics_exposition():
    r = client.get("/api/metrics", headers={"x-admin-token": "test-api-token"})
    assert r.status_code == 200
    assert "aijd_http_requests_total" in r.text
    assert r.headers["content-type"].startswith("text/plain")


def test_metrics_have_request_id_header():
    r = client.get("/healthz")
    assert len(r.headers.get("x-request-id", "")) == 32


def test_upstream_request_id_is_respected():
    """网关下发的合法 ID 必须原样透传，保证跨跳可关联。"""
    rid = "0f8fad5b-d9cb-469f-a165-70867728950e"
    r = client.get("/healthz", headers={"x-request-id": rid})
    assert r.headers["x-request-id"] == rid


def test_invalid_request_id_is_replaced_not_rejected():
    """外部 ID 不合法时重置而不是 400：请求本身是合法的。"""
    r = client.get("/healthz", headers={"x-request-id": "not a valid id!!"})
    assert r.status_code == 200
    assert r.headers["x-request-id"] != "not a valid id!!"
    assert len(r.headers["x-request-id"]) == 32


def test_client_rid_is_quarantined():
    """客户端自报的 ID 只作为对账字段，不能覆盖内部 ID。"""
    r = client.get("/healthz", headers={"x-client-request-id": "client-abc-123"})
    assert r.headers["x-request-id"] != "client-abc-123"
    assert len(r.headers["x-request-id"]) == 32


def test_job_unknown_returns_404():
    r = client.get("/api/jobs/nope:nope", headers={"x-admin-token": "test-api-token"})
    assert r.status_code == 404
