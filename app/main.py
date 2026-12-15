"""FastAPI application lifecycle and component wiring."""
from __future__ import annotations
import asyncio, logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.config import settings
from app.api.routes import router
from app.core.admission_controller import AdmissionController
from app.core.model_router import ModelRouter
from app.core.queue_manager import QueueManager
from app.core.scheduler import Scheduler
from app.core.worker_manager import WorkerManager
from app.inference.ollama_client import OllamaClient
from app.monitoring.metrics import Metrics
from app.storage.database import Database

logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(name)s %(message)s")
@asynccontextmanager
async def lifespan(application: FastAPI):
    db=Database(settings.database_path); await asyncio.to_thread(db.initialize)
    historical_tps=await asyncio.to_thread(db.recent_mean_throughput)
    queue=QueueManager(settings.max_queue_size)
    scheduler=Scheduler(settings.scheduling_policy, aging_seconds=settings.scheduler_aging_seconds,
        starvation_seconds=settings.scheduler_starvation_seconds,
        fallback_throughput_tps=settings.scheduler_fallback_throughput_tps,
        time_weight=settings.scheduler_time_weight, aging_weight=settings.scheduler_aging_weight,
        urgency_weight=settings.scheduler_urgency_weight, historical_throughput_tps=historical_tps)
    backend=OllamaClient(settings.ollama_url,settings.request_timeout); metrics=Metrics()
    model_router=ModelRouter(weights={"quality":settings.qara_quality_weight,"latency":settings.qara_latency_weight,"resource":settings.qara_resource_weight},default_model=settings.default_model)
    from app.routing.model_registry import ModelRegistry
    registry=ModelRegistry(db,settings.model_context_length)
    try: registry.refresh({"models":await backend.models()})
    except Exception as exc: registry.mark_unavailable(str(exc))
    effective_active_limit=min(settings.max_concurrency,settings.worker_count)
    admission=AdmissionController(effective_active_limit,settings.max_ram_percent,settings.max_gpu_memory_percent,database=db)
    workers=WorkerManager(queue,scheduler,model_router,admission,backend,db,metrics,settings.default_model,settings.worker_count,registry,settings)
    application.state.settings=settings; application.state.database=db; application.state.queue=queue; application.state.backend=backend
    application.state.metrics=metrics; application.state.router=model_router; application.state.registry=registry; application.state.admission=admission; application.state.workers=workers; application.state.experiments={}; application.state.benchmark_lock=asyncio.Lock()
    await workers.start()
    async def run_exp(count,arrival_rate,repetitions=1,comparison_id=None,scenario="mixed",seed=42):
        from app.experiments.runner import run_experiment
        return await run_experiment(workers,queue,count,arrival_rate,repetitions=repetitions,comparison_id=comparison_id,scenario=scenario,seed=seed)
    application.state.experiment_runner=run_exp
    async def telemetry_loop():
        from app.monitoring.system_monitor import sample_system
        while True:
            try:
                values=await asyncio.to_thread(sample_system); queued=await queue.queue_snapshot(); state=await admission.status()
                await asyncio.to_thread(db.save_telemetry,values,state["active"],len(queued),settings.worker_count)
            except Exception: logging.getLogger(__name__).exception("Telemetry sampling failed")
            await asyncio.sleep(settings.telemetry_interval)
    telemetry=asyncio.create_task(telemetry_loop(),name="telemetry")
    try: yield
    finally:
        telemetry.cancel(); await asyncio.gather(telemetry,return_exceptions=True); await workers.stop()

app=FastAPI(title="ElasticLLM",version="0.1.0",lifespan=lifespan); app.include_router(router)
