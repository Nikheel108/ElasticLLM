"""Asynchronous pool that schedules, admits and executes queued requests."""
from __future__ import annotations
import asyncio, logging, time
from datetime import datetime, timezone
from app.schemas import RequestStatus

log=logging.getLogger(__name__)
class WorkerManager:
    def __init__(self, queue, scheduler, router, admission, backend, database, metrics, model: str, worker_count: int, registry=None, settings=None):
        self.queue=queue; self.scheduler=scheduler; self.router=router; self.admission=admission; self.backend=backend; self.database=database; self.metrics=metrics
        self.model=model; self.worker_count=worker_count; self.registry=registry; self.settings=settings; self.tasks=[]; self.stopping=False
    async def start(self): self.tasks=[asyncio.create_task(self._worker(i),name=f"elasticllm-worker-{i}") for i in range(self.worker_count)]
    async def stop(self):
        self.stopping=True
        for task in self.tasks: task.cancel()
        await asyncio.gather(*self.tasks,return_exceptions=True)
    async def _worker(self, worker_id):
        while True:
            req=await self.queue.next(self.scheduler,self.admission)
            if req.status is RequestStatus.FAILED: continue
            reason=req.admission_reason
            try:
                await asyncio.to_thread(self.database.save_admission,req.request_id,True,reason)
                await self._execute(req,reason)
            finally: await self.admission.release()
    async def _execute(self, req, admission_reason):
        start=datetime.now(timezone.utc); req.dispatched_at=start; req.status=RequestStatus.RUNNING
        try:
            try:
                models=await self.backend.models()
                if self.registry: self.registry.refresh({"models":models})
            except Exception as exc:
                if self.registry: self.registry.mark_unavailable(str(exc))
            if self.registry:
                self.router.profiles={row["identifier"]:row for row in self.registry.list_models() if row["available"]}
                available=self.registry.identifiers()
            else:
                available=[item.get("name",item.get("model")) for item in models] if "models" in locals() else list(self.router.profiles)
            from app.monitoring.system_monitor import sample_system
            pressure=await asyncio.to_thread(sample_system)
            if not req.auto_route and not req.requested_model:
                raise ValueError("Manual routing requires a model identifier")
            req.selected_model,route_reason=self.router.select(req, available=available,
                manual_model=req.requested_model if not req.auto_route else None,resource_pressure=pressure)
            req.routing_reason=route_reason
            await asyncio.to_thread(self.database.save_routing,req.request_id,req.selected_model,route_reason)
            await asyncio.to_thread(self.database.save_request,req)
            if self.settings:
                generated=await self.backend.generate(req.prompt,req.selected_model,req.max_output_tokens,req.temperature,keep_alive=self.settings.model_keep_alive,context_length=self.settings.model_context_length)
            else:
                generated=await self.backend.generate(req.prompt,req.selected_model,req.max_output_tokens,req.temperature)
            req.result={"text":generated.text,"model":generated.model,"prompt_tokens":generated.prompt_tokens,"generated_tokens":generated.generated_tokens,
                "prompt_eval_duration_ms":generated.prompt_eval_duration_ms,"generation_duration_ms":generated.generation_duration_ms,
                "backend_duration_ms":generated.backend_duration_ms,"end_to_end_ms":None,"ttft_ms":generated.ttft_ms}
            req.status=RequestStatus.COMPLETED; output_tokens=generated.generated_tokens or 0
            queue_wait=(start-req.submitted_at).total_seconds()*1000
            completed_at=datetime.now(timezone.utc)
            end_to_end=(completed_at-req.submitted_at).total_seconds()*1000
            req.result["end_to_end_ms"]=end_to_end
            row={"request_id":req.request_id,"scheduling_policy":self.scheduler.policy,"dispatch_at":start.isoformat(),"completion_at":completed_at.isoformat(),
                "queue_wait_ms":queue_wait,"end_to_end_ms":end_to_end,"ttft_ms":None,"prompt_tokens":generated.prompt_tokens,"output_tokens":output_tokens,
                "deadline_ms":req.deadline_ms,"model":generated.model,"backend_duration_ms":generated.backend_duration_ms,
                "tokens_per_second":output_tokens/(generated.generation_duration_ms/1000) if generated.generation_duration_ms else None,
                "success":1,"deadline_met":int(req.deadline_ms is None or end_to_end<=req.deadline_ms)}
            self.scheduler.record_observation(row["tokens_per_second"])
            await self.metrics.add({**row,"success":True,"model":req.selected_model,"status":req.status.value})
            await asyncio.to_thread(self.database.save_run,row)
        except asyncio.CancelledError:
            req.status=RequestStatus.FAILED; req.error="Worker shut down during inference"; raise
        except Exception as exc:
            log.exception("Request %s failed",req.request_id); req.status=RequestStatus.FAILED; req.error=str(exc)
            row={"request_id":req.request_id,"scheduling_policy":self.scheduler.policy,"dispatch_at":start.isoformat(),"completion_at":datetime.now(timezone.utc).isoformat(),
                "queue_wait_ms":(start-req.submitted_at).total_seconds()*1000,"end_to_end_ms":(datetime.now(timezone.utc)-req.submitted_at).total_seconds()*1000,
                "ttft_ms":None,"prompt_tokens":req.input_tokens,"output_tokens":0,"tokens_per_second":None,"success":0,"deadline_met":0,"model":req.selected_model,"backend_duration_ms":None}
            row["deadline_ms"]=req.deadline_ms
            await self.metrics.add({**row,"success":False,"status":req.status.value,"error":req.error}); await asyncio.to_thread(self.database.save_run,row)
        finally:
            req.completed_at=datetime.now(timezone.utc); await asyncio.to_thread(self.database.save_request,req)
