import asyncio
import pytest
from app.core.admission_controller import AdmissionController
from app.core.model_router import ModelRouter
from app.core.queue_manager import QueueManager
from app.core.scheduler import Scheduler
from app.core.worker_manager import WorkerManager
from app.inference.base import GenerationResult
from app.monitoring.metrics import Metrics
from app.schemas import InferenceRequest, RequestStatus
from app.storage.database import Database

class FakeBackend:
    async def generate(self,prompt,model,max_tokens,temperature):
        return GenerationResult("answer",model,3,2,1,2,3)

@pytest.mark.asyncio
async def test_worker_runs_request_and_persists_measurements(tmp_path,monkeypatch):
    monkeypatch.setattr("app.core.admission_controller.sample_system",lambda:{"ram_percent":10,"gpu_memory_used_gb":None,"gpu_memory_total_gb":None})
    database=Database(str(tmp_path/"db.sqlite")); database.initialize()
    queue=QueueManager(5); metrics=Metrics()
    workers=WorkerManager(queue,Scheduler("fifo"),ModelRouter(),AdmissionController(1),FakeBackend(),database,metrics,"qwen2.5:1.5b",1)
    await workers.start()
    try:
        item=await queue.submit(InferenceRequest(prompt="test"))
        for _ in range(100):
            stored=database.get_request(item.request_id)
            if item.status in (RequestStatus.COMPLETED,RequestStatus.FAILED) and stored and stored["status"] in {"COMPLETED","FAILED"}: break
            await asyncio.sleep(.01)
        assert item.status is RequestStatus.COMPLETED
        assert item.result["ttft_ms"] is None
        assert len(database.rows("inference_runs"))==1
        assert database.get_request(item.request_id)["status"]=="COMPLETED"
    finally: await workers.stop()
