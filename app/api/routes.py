"""FastAPI route definitions."""
from __future__ import annotations
import asyncio, csv, io, json, uuid
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Request, Response
from app.schemas import InferenceRequest, RequestAccepted, RequestStatus
from app.core.queue_manager import QueueFullError
from app.experiments.workload_generator import SCENARIOS

router=APIRouter()
@router.get("/health")
async def health(request: Request):
    app=request.app.state; available=await app.backend.is_available()
    return {"status":"ok" if available else "degraded","backend":"ollama","backend_available":available,"model":app.settings.default_model}
@router.get("/system/status")
async def system_status(request: Request):
    app=request.app.state
    rows=await app.queue.snapshot(); pending=await app.queue.queue_snapshot(); admission=await app.admission.status()
    # Admission.status() already takes the current whole-host resource sample.
    # Reuse it here instead of running nvidia-smi/psutil a second time per poll.
    telemetry=admission["telemetry"]
    return {**telemetry,"active_requests":sum(r.status==RequestStatus.RUNNING for r in rows),"waiting_requests":len(pending),"active_workers":admission["active"],"worker_capacity":app.settings.worker_count,"max_concurrency":admission["max_concurrency"],"scheduling_policy":app.workers.scheduler.policy,
            "scheduler_throughput_tokens_per_second":app.workers.scheduler.throughput_tps,"scheduler_estimate_source":app.workers.scheduler.estimate_source}
@router.post("/api/v1/requests",response_model=RequestAccepted,status_code=202)
async def submit(data: InferenceRequest, request: Request):
    if data.max_output_tokens > request.app.state.settings.max_output_tokens:
        raise HTTPException(422,f"max_output_tokens cannot exceed configured limit ({request.app.state.settings.max_output_tokens})")
    try: item=await request.app.state.queue.submit(data)
    except QueueFullError as exc: raise HTTPException(429,str(exc),headers={"Retry-After":"2"})
    return RequestAccepted(request_id=item.request_id,status=item.status)
@router.get("/api/v1/requests")
async def list_requests(request: Request, limit: int=100):
    rows=await request.app.state.queue.snapshot(); return [r.to_dict() for r in rows[-max(1,min(limit,500)):]]
@router.get("/api/v1/requests/{request_id}")
async def get_request(request_id: str, request: Request):
    item=await request.app.state.queue.get(request_id)
    if item is None:
        stored=await asyncio.to_thread(request.app.state.database.get_request,request_id)
        if stored is not None: return stored
        raise HTTPException(404,"Request not found")
    return item.to_dict()
@router.post("/api/v1/requests/{request_id}/cancel")
async def cancel_request(request_id: str, request: Request):
    if not await request.app.state.queue.cancel(request_id): raise HTTPException(409,"Request is missing or can no longer be cancelled")
    return {"request_id":request_id,"status":"CANCELLED"}
@router.get("/api/v1/queue")
async def queue_status(request: Request):
    app=request.app.state; queued=await app.queue.ordered_snapshot(app.workers.scheduler); admission=await app.admission.status()
    return {"waiting":len(queued),"max_size":app.settings.max_queue_size,"active":admission["active"],"admission":admission,"requests":[r.to_dict() for r in queued]}

@router.get("/api/v1/scheduler/preview")
async def scheduler_preview(request: Request):
    app=request.app.state
    queued=await app.queue.ordered_snapshot(app.workers.scheduler)
    details=app.workers.scheduler.preview(queued)
    admission=await app.admission.status()
    return {"policy":app.workers.scheduler.policy,"selected_request_id":details[0]["request_id"] if details else None,
            "estimate_source":app.workers.scheduler.estimate_source,"throughput_tokens_per_second":app.workers.scheduler.throughput_tps,
            "admission":admission,"requests":details}
@router.get("/api/v1/metrics")
async def metrics(request: Request): return await request.app.state.metrics.summary()
@router.get("/api/v1/models")
async def models(request: Request):
    app=request.app.state
    try: available=await app.backend.models()
    except Exception as exc: available=[]; error=str(exc)
    else: error=None
    return {"configured":list(app.router.profiles),"available":available,"default":app.settings.default_model,"error":error}
@router.get("/api/v1/policies")
async def policies():
    from app.core.scheduler import POLICIES, POLICY_ALIASES
    return {"policies":POLICIES,"aliases":POLICY_ALIASES}
@router.post("/api/v1/experiments/run",status_code=202)
async def start_experiment(request: Request, count: int=100, arrival_rate: float=1.0, repetitions: int=1, scenario: str="mixed", seed: int=42):
    if not 1<=count<=1000 or arrival_rate<=0 or not 1<=repetitions<=10: raise HTTPException(422,"count must be 1..1000, arrival_rate positive, and repetitions 1..10")
    if scenario not in SCENARIOS: raise HTTPException(422,f"scenario must be one of: {', '.join(SCENARIOS)}")
    if any(not info["task"].done() for info in request.app.state.experiments.values()):
        raise HTTPException(409,"A comparison campaign is already running")
    experiment_id=str(uuid.uuid4())
    task=asyncio.create_task(request.app.state.experiment_runner(count,arrival_rate,repetitions,experiment_id,scenario,seed))
    request.app.state.experiments[experiment_id]={"task":task,"started_at":datetime.now(timezone.utc).isoformat(),"scenario":scenario,"seed":seed,"count":count,"repetitions":repetitions}
    return {"experiment_id":experiment_id,"comparison_id":experiment_id,"status":"RUNNING","scenario":scenario,"seed":seed,"policies":["fifo","sjf","priority","raads"]}
@router.get("/api/v1/experiments")
async def experiments(request: Request):
    return [{"experiment_id":eid,"comparison_id":eid,"status":"COMPLETED" if info["task"].done() and not info["task"].exception() else "FAILED" if info["task"].done() else "RUNNING","started_at":info["started_at"],"scenario":info["scenario"],"seed":info["seed"]} for eid,info in request.app.state.experiments.items()]
@router.get("/api/v1/experiments/{experiment_id}")
async def experiment_detail(experiment_id: str, request: Request):
    info=request.app.state.experiments.get(experiment_id)
    if not info: raise HTTPException(404,"Experiment not found")
    task=info["task"]
    if not task.done(): return {"experiment_id":experiment_id,"status":"RUNNING"}
    if task.exception(): return {"experiment_id":experiment_id,"status":"FAILED","error":str(task.exception())}
    return {"experiment_id":experiment_id,"status":"COMPLETED","results":task.result()}
@router.get("/api/v1/experiments/{experiment_id}/export")
async def experiment_export(experiment_id: str, request: Request):
    info=request.app.state.experiments.get(experiment_id)
    if not info: raise HTTPException(404,"Experiment not found")
    if not info["task"].done(): raise HTTPException(409,"Experiment is still running")
    if info["task"].exception(): raise HTTPException(500,"Experiment failed")
    data=io.StringIO(); writer=csv.DictWriter(data,fieldnames=["experiment_id","comparison_id","policy","repetition","scenario","seed","summary","aggregate_variability"]); writer.writeheader()
    for row in info["task"].result(): writer.writerow({**row,"summary":json.dumps(row["summary"]),"aggregate_variability":json.dumps(row["aggregate_variability"])})
    return Response(data.getvalue(),media_type="text/csv",headers={"Content-Disposition":f"attachment; filename={experiment_id}.csv"})
