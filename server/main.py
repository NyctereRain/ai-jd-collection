"""后台服务入口：FastAPI 应用。

启动：
    uvicorn server.main:app --host 127.0.0.1 --port 8788
"""
from __future__ import annotations

import logging
import time
from collections import defaultdict
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, metrics, request_id, runner, settings, store

logging.basicConfig(level=logging.INFO,
                    format='{"ts":"%(asctime)s","level":"%(levelname)s","msg":"%(message)s"}')
log = logging.getLogger("aijd")

app = FastAPI(title="AI JD Collection Admin", version="1.0.0", docs_url="/api/docs",
              openapi_url="/api/openapi.json", redoc_url=None)

_attempts: dict[str, list[float]] = defaultdict(list)


# ---------------------------------------------------------------- 模型
class LoginIn(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class RefreshIn(BaseModel):
    steps: list[str] | None = None
    llm: bool = True


# ---------------------------------------------------------------- 中间件
@app.middleware("http")
async def access_log(request: Request, call_next):
    # 双 ID：内部 ID 用于日志主键；客户端传来的 ID 只做对账，且经过清洗
    rid, rid_source = request_id.ensure(request.headers.get("x-request-id"))
    client_rid = request_id.sanitize(request.headers.get("x-client-request-id"))
    request.state.rid = rid
    request.state.client_rid = client_rid
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:                                    # noqa: BLE001
        metrics.inc("aijd_http_requests_total", {"path": request.url.path, "status": "500"})
        log.exception("unhandled error rid=%s path=%s", rid, request.url.path)
        raise
    cost = time.perf_counter() - start
    metrics.inc("aijd_http_requests_total",
                {"method": request.method, "path": request.url.path, "status": str(response.status_code)})
    metrics.inc("aijd_http_request_seconds_sum", value=cost)
    response.headers["X-Request-ID"] = rid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.url.path.startswith("/api") and request.url.path != "/api/metrics":
        log.info("rid=%s rid_source=%s client_rid=%s method=%s path=%s status=%s dur=%.3fs",
                 rid, rid_source, client_rid or "-", request.method, request.url.path,
                 response.status_code, cost)
    return response


# ---------------------------------------------------------------- 健康检查
@app.get("/healthz", include_in_schema=False)
def healthz() -> dict:
    """存活探针：进程活着就返回 200，不碰磁盘与数据库。"""
    return {"status": "ok"}


@app.get("/readyz", include_in_schema=False)
def readyz() -> JSONResponse:
    """就绪探针：依赖（数据库、导出数据、鉴权配置）都可用才算就绪。"""
    checks = {
        "db": (settings.DATA / "jd.sqlite3").exists(),
        "data_export": (settings.SITE / "data" / "jobs.json").exists(),
        "auth_configured": auth.auth_configured(),
    }
    ok = all(checks.values())
    return JSONResponse({"status": "ready" if ok else "degraded", "checks": checks},
                        status_code=200 if ok else 503)


# ---------------------------------------------------------------- 鉴权
@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, response: Response) -> dict:
    if not auth.auth_configured():
        raise HTTPException(status_code=503, detail="服务端未配置 AIJD_ADMIN_PASSWORD")
    ip = (request.client.host if request.client else "unknown") or "unknown"
    now = time.time()
    _attempts[ip] = [t for t in _attempts[ip] if now - t < 60]
    if len(_attempts[ip]) >= settings.LOGIN_RATE:
        metrics.inc("aijd_login_failures_total", {"reason": "rate_limited"})
        raise HTTPException(status_code=429, detail="尝试过于频繁，请一分钟后再试")
    _attempts[ip].append(now)

    if not auth.check_credentials(body.password):
        metrics.inc("aijd_login_failures_total", {"reason": "bad_password"})
        raise HTTPException(status_code=401, detail="密码错误")

    token = auth.sign_session()
    secure = (settings.COOKIE_SECURE == "1"
              or (settings.COOKIE_SECURE == "auto"
                  and (request.url.scheme == "https"
                       or request.headers.get("x-forwarded-proto") == "https")))
    response.set_cookie(auth.COOKIE_NAME, token, max_age=settings.SESSION_TTL,
                        httponly=True, samesite="lax", secure=secure, path="/")
    _attempts[ip].clear()
    log.info("login ok ip=%s", ip)
    return {"ok": True, "expires_in": settings.SESSION_TTL}


@app.post("/api/auth/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(auth.COOKIE_NAME, path="/")
    return {"ok": True}


@app.get("/api/session")
def session(user: dict = Depends(auth.current_admin)) -> dict:
    return {"user": user}


# ---------------------------------------------------------------- 只读接口
@app.get("/api/overview")
def overview(user: dict = Depends(auth.current_admin)) -> dict:
    data = store.overview()
    metrics.gauge("aijd_postings_open", data["counts"]["open"])
    metrics.gauge("aijd_llm_cost_cny", data["cost"]["cost_cny"])
    data["refresh"] = {k: v for k, v in runner.read_state().items() if k != "log"}
    return data


@app.get("/api/runs")
def runs(limit: int = 15, user: dict = Depends(auth.current_admin)) -> dict:
    limit = max(1, min(limit, 100))
    return {"items": store.last_runs(limit)}


@app.get("/api/cost")
def cost(user: dict = Depends(auth.current_admin)) -> dict:
    return store.cost_ledger()


@app.get("/api/sources/health")
def sources_health(limit: int = 10, user: dict = Depends(auth.current_admin)) -> dict:
    return {"items": store.sources_health(max(1, min(limit, 30)))}


@app.get("/api/jobs/{job_id:path}")
def job(job_id: str, user: dict = Depends(auth.current_admin)) -> dict:
    item = store.job_detail(job_id)
    if not item:
        raise HTTPException(status_code=404, detail="岗位不存在")
    return item


# ---------------------------------------------------------------- 触发刷新
@app.post("/api/refresh", status_code=202)
def refresh(body: RefreshIn, user: dict = Depends(auth.current_admin)) -> dict:
    try:
        state = runner.start(body.steps or ["collect", "export", "analyze"], use_llm=body.llm)
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    metrics.inc("aijd_refresh_total", {"trigger": user.get("via", "?")})
    return {"job_id": state["job_id"], "steps": state["steps"], "status": state["status"]}


@app.get("/api/refresh")
def refresh_status(tail: int = 120, user: dict = Depends(auth.current_admin)) -> dict:
    state = dict(runner.read_state())
    state["tail"] = runner.tail(max(1, min(tail, 500)))
    state["alive"] = runner.is_running()
    return state


@app.post("/api/refresh/reset")
def refresh_reset(user: dict = Depends(auth.current_admin)) -> dict:
    """僵尸任务逃生口：进程被杀后状态会停在 running，用它恢复可提交状态。"""
    try:
        state = runner.reset()
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"status": state["status"], "job_id": state.get("job_id")}


# ---------------------------------------------------------------- 指标
@app.get("/api/metrics")
def prometheus(request: Request, user: dict = Depends(auth.current_admin)) -> PlainTextResponse:
    runs = store.last_runs(1)
    metrics.gauge("aijd_collection_failed_sources", len(runs[0]["sources_failed"]) if runs else -1)
    metrics.gauge("aijd_collection_last_run_timestamp_seconds",
                  store.run_timestamp(runs[0]["finished_at"]) if runs else 0)
    return PlainTextResponse(metrics.render(), media_type="text/plain; version=0.0.4")


# ---------------------------------------------------------------- 静态页面
@app.get("/", include_in_schema=False)
def index() -> RedirectResponse:
    return RedirectResponse("/admin/")


STATIC_DIR = Path(__file__).resolve().parent / "static"
# 复用主站的设计令牌，保证后台与前台同一套视觉语言
# check_dir=False：assets 由 amegou.com 仓库在部署时同步过来，CI 或首次启动时目录可能还不存在
app.mount("/assets", StaticFiles(directory=str(settings.SITE / "assets"), check_dir=False), name="assets")
app.mount("/admin", StaticFiles(directory=str(STATIC_DIR), html=True), name="admin")
