import asyncio
import os
import threading
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from prometheus_client import Gauge
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel

SERVICE_NAME = "orders"
DBSVC_URL = os.environ.get("DBSVC_URL", "http://dbsvc.selfheal-demo.svc.cluster.local:8000")
PAYMENTS_URL = os.environ.get("PAYMENTS_URL", "http://payments.selfheal-demo.svc.cluster.local:8000")

_lock = threading.Lock()
_state = {
    "cpu_spike_enabled": False,
    "mem_leak_enabled": False,
    "dep_down_enabled": False,
    "circuit_breaker_enabled": False,
}
_cpu_threads: list[threading.Thread] = []
_leaked_chunks: list[bytearray] = []

g_cpu_spike = Gauge("app_chaos_cpu_spike_enabled", "CPU spike chaos flag", ["service"])
g_mem_leak_enabled = Gauge("app_chaos_mem_leak_enabled", "Mem leak chaos flag", ["service"])
g_mem_leak_bytes = Gauge("app_chaos_mem_leak_bytes", "Leaked memory bytes", ["service"])
g_dep_down = Gauge("app_chaos_dep_down_enabled", "Dependency down chaos flag", ["service"])
g_circuit_breaker = Gauge("app_resilience_circuit_breaker_enabled", "Circuit breaker flag", ["service"])

for _g in (g_cpu_spike, g_mem_leak_enabled, g_mem_leak_bytes, g_dep_down, g_circuit_breaker):
    _g.labels(service=SERVICE_NAME).set(0)


def _cpu_burn_loop():
    while _state["cpu_spike_enabled"]:
        _ = sum(i * i for i in range(2000))


def _start_cpu_threads(n: int):
    for _ in range(n):
        t = threading.Thread(target=_cpu_burn_loop, daemon=True)
        t.start()
        _cpu_threads.append(t)


async def _mem_leak_task():
    while True:
        await asyncio.sleep(1)
        if _state["mem_leak_enabled"]:
            _leaked_chunks.append(bytearray(5 * 1024 * 1024))
            g_mem_leak_bytes.labels(service=SERVICE_NAME).set(len(_leaked_chunks) * 5 * 1024 * 1024)


def _bad_config_watchdog():
    time.sleep(5)
    os._exit(1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_mem_leak_task())
    if os.environ.get("BAD_CONFIG", "false").lower() == "true":
        threading.Thread(target=_bad_config_watchdog, daemon=True).start()
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan)
Instrumentator().instrument(app).expose(app)

CHAOS_TOKEN = os.environ.get("CHAOS_TOKEN", "")


def require_chaos_token(x_chaos_token: str = Header(default="")):
    if not CHAOS_TOKEN or x_chaos_token != CHAOS_TOKEN:
        raise HTTPException(status_code=403, detail="chaos endpoints disabled or bad token")


CPU_COST_MS = float(os.environ.get("CPU_COST_MS", "0"))
DEP_DOWN = os.environ.get("DEP_DOWN", "false").lower() == "true"


@app.middleware("http")
async def cpu_cost_middleware(request, call_next):
    if CPU_COST_MS > 0 and request.url.path not in ("/healthz", "/metrics"):
        end = time.perf_counter() + CPU_COST_MS / 1000.0
        while time.perf_counter() < end:
            pass
    return await call_next(request)


class ChaosToggle(BaseModel):
    enable: bool
    threads: int = 4


class SimpleToggle(BaseModel):
    enable: bool


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.post("/chaos/crash", dependencies=[Depends(require_chaos_token)])
async def chaos_crash():
    threading.Timer(0.5, lambda: os._exit(1)).start()
    return {"ok": True, "service": SERVICE_NAME, "flag": "crash", "enabled": True}


@app.get("/chaos/state", dependencies=[Depends(require_chaos_token)])
async def chaos_state():
    return dict(_state)



@app.post("/chaos/mem_leak", dependencies=[Depends(require_chaos_token)])
async def chaos_mem_leak(body: SimpleToggle):
    with _lock:
        _state["mem_leak_enabled"] = body.enable
    g_mem_leak_enabled.labels(service=SERVICE_NAME).set(1 if body.enable else 0)
    return {"ok": True, "service": SERVICE_NAME, "flag": "mem_leak", "enabled": body.enable}



@app.post("/resilience/circuit_breaker", dependencies=[Depends(require_chaos_token)])
async def resilience_circuit_breaker(body: SimpleToggle):
    with _lock:
        _state["circuit_breaker_enabled"] = body.enable
    g_circuit_breaker.labels(service=SERVICE_NAME).set(1 if body.enable else 0)
    return {"ok": True, "service": SERVICE_NAME, "flag": "circuit_breaker", "enabled": body.enable}


async def _call_db():
    if _state["circuit_breaker_enabled"]:
        return {"rows": "cached"}, True
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(f"{DBSVC_URL}/db/query")
        return (resp.json(), True) if resp.status_code == 200 else (None, False)
    except httpx.HTTPError:
        return None, False


async def _call_payments():
    if _state["circuit_breaker_enabled"]:
        return {"status": "fallback"}, True
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(f"{PAYMENTS_URL}/payments/verify")
        return (resp.json(), True) if resp.status_code == 200 else (None, False)
    except httpx.HTTPError:
        return None, False


@app.get("/orders/sample")
async def orders_sample():
    (db_result, db_ok), (pay_result, pay_ok) = await asyncio.gather(_call_db(), _call_payments())
    if not db_ok or not pay_ok:
        return JSONResponse(status_code=503, content={"status": "unverified"})
    return {"db": db_result, "payments": pay_result}
