"""FastAPI route definitions."""
from __future__ import annotations
import asyncio, csv, io, json, uuid
import random
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from app.schemas import InferenceRequest, RequestAccepted, RequestStatus
from app.core.queue_manager import QueueFullError
from app.experiments.workload_generator import SCENARIOS

router=APIRouter()

class DefaultModelUpdate(BaseModel):
    model: str = Field(min_length=1,max_length=200)

class ModelRoutingExperimentRequest(BaseModel):
    mode: str
    models: list[str] = Field(default_factory=list)
    count: int = Field(default=10,ge=1,le=1000)
    arrival_rate: float = Field(default=1.0,gt=0)
    scenario: str = "mixed"
    seed: int = 42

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
    try:
        running=await app.backend.running_models()
        ollama_models=[]
        for model in running:
            from app.experiments.routing_results import ollama_processor_placement
            size=int(model.get("size") or 0); vram=int(model.get("size_vram") or 0)
            placement=ollama_processor_placement(size,vram)
            ollama_models.append({"name":model.get("name"),"size_bytes":size,"vram_bytes":vram,"processor_placement":placement})
    except Exception: ollama_models=[]
    return {**telemetry,"ollama_loaded_models":ollama_models,"ollama_loaded_model":", ".join(m["name"] for m in ollama_models if m.get("name")) or None,
            "ollama_processor_placement":ollama_models[0]["processor_placement"] if len(ollama_models)==1 else "mixed" if ollama_models else "unknown",
            "active_requests":sum(r.status==RequestStatus.RUNNING for r in rows),"waiting_requests":len(pending),"active_workers":admission["active"],"worker_capacity":app.settings.worker_count,"max_concurrency":admission["max_concurrency"],"scheduling_policy":app.workers.scheduler.policy,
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
    try:
        raw=await app.backend.models(); details=app.registry.refresh({"models":raw})
    except Exception as exc:
        app.registry.mark_unavailable(str(exc)); details=app.registry.list_models()
    return {"configured":list(app.router.profiles),"available":app.registry.identifiers(),"models":details,"default":app.settings.default_model,"error":app.registry.error,"last_refreshed":app.registry.last_refreshed}

@router.post("/api/v1/models/refresh")
async def refresh_models(request: Request):
    app=request.app.state
    try: details=app.registry.refresh({"models":await app.backend.models()})
    except Exception as exc:
        app.registry.mark_unavailable(str(exc)); raise HTTPException(503,f"Could not refresh Ollama models: {exc}")
    return {"models":details,"available":app.registry.identifiers(),"last_refreshed":app.registry.last_refreshed}

@router.put("/api/v1/models/default")
async def set_default_model(data: DefaultModelUpdate, request: Request):
    app=request.app.state
    if data.model not in app.registry.identifiers(): raise HTTPException(422,"Default model must be currently installed in Ollama")
    app.settings.default_model=data.model; app.router.default_model=data.model; app.workers.model=data.model
    return {"default":data.model,"persisted":False}

@router.get("/api/v1/models/routing-decisions")
async def routing_decisions(request: Request):
    return await asyncio.to_thread(request.app.state.database.rows,"routing_decisions",100)

@router.get("/api/v1/models/comparison")
async def model_comparison(request: Request):
    rows=await asyncio.to_thread(request.app.state.database.rows,"inference_runs",10000)
    grouped={}
    for row in rows:
        if not row.get("model"): continue
        group=grouped.setdefault(row["model"],{"model":row["model"],"runs":0,"latencies":[],"throughputs":[]})
        if row.get("success"):
            group["runs"]+=1
            if row.get("backend_duration_ms") is not None: group["latencies"].append(row["backend_duration_ms"])
            if row.get("tokens_per_second") is not None: group["throughputs"].append(row["tokens_per_second"])
    for row in grouped.values():
        row["average_latency_ms"]=sum(row["latencies"])/len(row["latencies"]) if row["latencies"] else None
        row["average_output_tokens_per_second"]=sum(row["throughputs"])/len(row["throughputs"]) if row["throughputs"] else None
        del row["latencies"]; del row["throughputs"]
    return list(grouped.values())

@router.post("/api/v1/models/benchmark")
async def benchmark_models(request: Request, seed: int=42):
    app=request.app.state
    if app.benchmark_lock.locked(): raise HTTPException(409,"A model benchmark is already running")
    async with app.benchmark_lock:
        try: app.registry.refresh({"models":await app.backend.models()}); names=app.registry.identifiers()
        except Exception: names=[]
        if not names: raise HTTPException(503,"No installed Ollama models are available")
        from app.routing.quality import evaluate
        from app.monitoring.system_monitor import sample_system
        suite=[
            {"id":"exact-blue","task":"exact_match","prompt":"Reply with exactly this one word and nothing else: BLUE","reference":"BLUE"},
            {"id":"summary-cats","task":"summarization","prompt":"Summarize in one sentence: Cats are small domesticated mammals. They often live with people and are valued as companions.","reference":"Cats are domesticated mammals commonly kept as companions."},
            {"id":"code-add","task":"code","prompt":"Write a Python function named add(a, b) that returns the sum of a and b. Output code only.","reference":"def add(a, b): return a + b"},
            {"id":"f1-capital","task":"token_f1","prompt":"What is the capital of France? Answer briefly.","reference":"Paris"},
        ]
        random.Random(seed).shuffle(suite)
        benchmark_id=str(uuid.uuid4()); output=[]
        for name in names:
            for case in suite:
                before=await asyncio.to_thread(sample_system)
                try: generated=await app.backend.generate(case["prompt"],name,96,0.0,keep_alive=app.settings.model_keep_alive,context_length=app.settings.model_context_length)
                except Exception as exc: output.append({"model":name,"prompt_id":case["id"],"error":str(exc)}); continue
                after=await asyncio.to_thread(sample_system)
                measured_tokens=generated.generated_tokens
                tps=(measured_tokens/(generated.generation_duration_ms/1000) if measured_tokens is not None and generated.generation_duration_ms else None)
                result=evaluate(case["task"],generated.text,case["reference"])
                row={"benchmark_id":benchmark_id,"seed":seed,"model":generated.model,"task_type":case["task"],"prompt_id":case["id"],"backend":"ollama",
                    "total_latency_ms":generated.backend_duration_ms,"backend_duration_ms":generated.backend_duration_ms,"ttft_ms":generated.ttft_ms,"input_tokens":generated.prompt_tokens,"output_tokens":measured_tokens,
                    "output_tokens_per_second":tps,"cpu_percent":after.get("cpu_percent"),"ram_used_gb":after.get("ram_used_gb"),"ram_percent":after.get("ram_percent"),
                    "gpu_utilization":after.get("gpu_utilization"),"gpu_memory_used_gb":after.get("gpu_memory_used_gb"),"gpu_memory_total_gb":after.get("gpu_memory_total_gb"),
                    "answer":generated.text,"created_at":datetime.now(timezone.utc).isoformat()}
                await asyncio.to_thread(app.database.save_benchmark_run,row)
                if result:
                    metric,score=result
                    await asyncio.to_thread(app.database.save_quality_evaluation,name,case["task"],metric,score,case["id"])
                    row["quality_metric"]=metric; row["quality_score"]=score
                output.append(row)
        return {"benchmark_id":benchmark_id,"seed":seed,"models":names,"runs":output,"execution":"sequential"}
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

@router.post("/api/v1/experiments/model-routing/run",status_code=202)
async def start_model_routing_experiment(data: ModelRoutingExperimentRequest,request: Request):
    app=request.app.state
    if data.mode not in {"fixed","automatic","baselines"}: raise HTTPException(422,"mode must be fixed, automatic, or baselines")
    if data.scenario not in SCENARIOS: raise HTTPException(422,f"scenario must be one of: {', '.join(SCENARIOS)}")
    try: app.registry.refresh({"models":await app.backend.models()})
    except Exception as exc: raise HTTPException(503,f"Could not discover installed Ollama models: {exc}")
    available=set(app.registry.identifiers())
    if data.mode=="automatic": configurations=[{"name":"QARA automatic","mode":"automatic","model":None}]
    else:
        models=list(dict.fromkeys(data.models))
        if not models: raise HTTPException(422,"Select at least one installed model")
        unknown=set(models)-available
        if unknown: raise HTTPException(422,"Models are not currently installed: "+", ".join(sorted(unknown)))
        if data.mode=="fixed" and len(models)!=1: raise HTTPException(422,"Fixed Model requires exactly one model")
        configurations=[{"name":name,"mode":"manual","model":name} for name in models]
    if any(not info["task"].done() for info in app.experiments.values()): raise HTTPException(409,"Another experiment is already running")
    experiment_id=str(uuid.uuid4())
    async def run_model_routing():
        from app.experiments.runner import run_model_routing_experiment
        return await run_model_routing_experiment(app.workers,app.queue,experiment_id,data.count,data.arrival_rate,data.scenario,data.seed,configurations)
    task=asyncio.create_task(run_model_routing())
    app.experiments[experiment_id]={"task":task,"started_at":datetime.now(timezone.utc).isoformat(),"scenario":data.scenario,"seed":data.seed,"count":data.count,"type":"model_routing","configurations":configurations}
    return {"experiment_id":experiment_id,"status":"RUNNING","type":"model_routing","mode":data.mode,"configurations":configurations,"seed":data.seed}

@router.get("/api/v1/experiments/model-routing/{experiment_id}/{configuration}/requests")
async def model_routing_experiment_requests(experiment_id:str,configuration:str,request:Request):
    info=request.app.state.experiments.get(experiment_id)
    if not info or info.get("type")!="model_routing": raise HTTPException(404,"Model-routing experiment not found")
    if not info["task"].done(): raise HTTPException(409,"Experiment is still running")
    return await asyncio.to_thread(request.app.state.database.model_routing_requests,experiment_id,configuration)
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
