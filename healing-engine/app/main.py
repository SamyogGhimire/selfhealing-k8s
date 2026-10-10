import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from . import storage
from .orchestrator import Orchestrator
from .schemas import ClearRequest, PolicyRequest, SimulateRequest

orchestrator = Orchestrator()
_bg_task = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _bg_task
    storage.init_db()
    orchestrator.rebuild_bandit_from_history()
    _bg_task = asyncio.create_task(orchestrator.run_forever())
    yield
    orchestrator.stop()
    if _bg_task:
        _bg_task.cancel()


app = FastAPI(title="selfheal-k8s control-plane", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/api/status")
async def api_status():
    return await orchestrator.status()


@app.post("/api/simulate")
async def api_simulate(req: SimulateRequest):
    try:
        req.validate_choice()
        incident_id = await orchestrator.inject_fault(req.fault_type, req.target)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "incident_id": incident_id}


@app.post("/api/simulate/clear")
async def api_simulate_clear(req: ClearRequest):
    try:
        results = await orchestrator.clear_fault(req.target)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    failed = {k: v for k, v in results.items() if str(v).startswith("error") or v == "timeout"}
    return {"ok": not failed, "results": results, "failed": failed}


@app.get("/api/incidents")
async def api_incidents(limit: int = 50):
    return orchestrator.incidents(limit)


@app.get("/api/policy")
async def api_get_policy():
    return {"active": orchestrator.policy}


@app.post("/api/policy")
async def api_set_policy(req: PolicyRequest):
    try:
        await orchestrator.set_policy(req.active)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True}


@app.get("/api/stats")
async def api_stats():
    return orchestrator.stats()


@app.get("/api/settings")
async def api_get_settings():
    return orchestrator.safety.settings()


@app.post("/api/settings")
async def api_set_settings(values: dict):
    orchestrator.safety.update(values)
    return orchestrator.safety.settings()


@app.get("/api/approvals")
async def api_approvals():
    return orchestrator.approvals()


@app.post("/api/approvals/{incident_id}/approve")
async def api_approve(incident_id: int):
    if not orchestrator.approve(incident_id):
        raise HTTPException(status_code=404, detail="no pending approval for this incident")
    return {"ok": True}


@app.post("/api/approvals/{incident_id}/reject")
async def api_reject(incident_id: int):
    if not orchestrator.reject(incident_id):
        raise HTTPException(status_code=404, detail="no pending approval for this incident")
    return {"ok": True}
