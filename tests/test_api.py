import pytest
import asyncio
from types import SimpleNamespace
from pydantic import ValidationError
from app.schemas import InferenceRequest
from app.inference.ollama_client import OllamaClient
from app.core.queue_manager import QueueManager
from app.config import settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
def test_request_validation():
    with pytest.raises(ValidationError): InferenceRequest(prompt="",max_output_tokens=0)
@pytest.mark.asyncio
async def test_backend_unavailable_is_reported(monkeypatch):
    async def fail(*args,**kwargs): raise __import__("httpx").ConnectError("offline")
    monkeypatch.setattr("httpx.AsyncClient.get",fail)
    assert not await OllamaClient("http://127.0.0.1:1").is_available()

def test_api_accepts_and_enqueues_without_waiting():
    from app.api.routes import router
    app=FastAPI(); app.include_router(router); app.state.queue=QueueManager(10); app.state.settings=settings
    with TestClient(app) as client:
        response=client.post("/api/v1/requests",json={"prompt":"queued prompt"})
        assert response.status_code==202
        request_id=response.json()["request_id"]
        assert client.get(f"/api/v1/requests/{request_id}").json()["status"]=="PENDING"

def test_scheduler_preview_exposes_order_and_admission(monkeypatch):
    from app.api.routes import router
    from app.core.admission_controller import AdmissionController
    from app.core.scheduler import Scheduler
    async def make_queue():
        queue=QueueManager(10)
        await queue.submit(InferenceRequest(prompt="short",estimated_output_tokens=1))
        await queue.submit(InferenceRequest(prompt="x "*50,estimated_output_tokens=128))
        return queue
    queue=asyncio.run(make_queue())
    monkeypatch.setattr("app.core.admission_controller.sample_system",lambda:{"ram_percent":20,"gpu_memory_used_gb":None,"gpu_memory_total_gb":None})
    app=FastAPI(); app.include_router(router)
    app.state.queue=queue; app.state.workers=SimpleNamespace(scheduler=Scheduler("raads")); app.state.admission=AdmissionController(1)
    with TestClient(app) as client:
        result=client.get("/api/v1/scheduler/preview")
    assert result.status_code==200
    data=result.json()
    assert data["policy"]=="raads" and data["selected_request_id"]==data["requests"][0]["request_id"]
    assert data["requests"][0]["estimated_execution_time_seconds"] > 0
    assert "eligible" in data["admission"]

def test_scheduling_experiment_endpoint_still_starts():
    from app.api.routes import router
    async def runner(*args,**kwargs): return []
    app=FastAPI(); app.include_router(router); app.state.experiments={}; app.state.experiment_runner=runner
    with TestClient(app) as client:
        response=client.post("/api/v1/experiments/run?count=1&arrival_rate=1&repetitions=1&scenario=short&seed=4")
    assert response.status_code==202
    assert response.json()["policies"]==["fifo","sjf","priority","raads"]
