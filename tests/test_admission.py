import asyncio
import pytest
from app.core.admission_controller import AdmissionController
from app.core.queue_manager import QueueManager
from app.core.scheduler import Scheduler
from app.schemas import InferenceRequest, RequestStatus

@pytest.mark.asyncio
async def test_admission_concurrency_limit(monkeypatch):
    monkeypatch.setattr("app.core.admission_controller.sample_system",lambda:{"ram_percent":10,"gpu_memory_used_gb":None,"gpu_memory_total_gb":None})
    gate=AdmissionController(1); await gate.acquire()
    waiting=asyncio.create_task(gate.acquire()); await asyncio.sleep(.05)
    assert not waiting.done(); await gate.release(); await waiting; await gate.release()
@pytest.mark.asyncio
async def test_admission_when_telemetry_unavailable(monkeypatch):
    monkeypatch.setattr("app.core.admission_controller.sample_system",lambda:{"ram_percent":None,"gpu_memory_used_gb":None,"gpu_memory_total_gb":None})
    gate=AdmissionController(1); admitted,reason=await gate.acquire()
    assert admitted and "within concurrency" in reason

@pytest.mark.asyncio
async def test_resource_pressure_keeps_request_pending_until_eligible(monkeypatch):
    sample={"ram_percent":99,"gpu_memory_used_gb":None,"gpu_memory_total_gb":None}
    monkeypatch.setattr("app.core.admission_controller.sample_system",lambda:sample)
    gate=AdmissionController(1,max_ram_percent=92); queue=QueueManager(2)
    item=await queue.submit(InferenceRequest(prompt="wait for resources"))
    task=asyncio.create_task(queue.next(Scheduler("fifo"),gate))
    await asyncio.sleep(.1)
    assert not task.done()
    assert item.status is RequestStatus.PENDING
    assert item in await queue.queue_snapshot()
    sample["ram_percent"]=10
    selected=await asyncio.wait_for(task,1.5)
    assert selected is item
    assert (await gate.status())["active"] == 1
    await gate.release()

@pytest.mark.asyncio
async def test_gpu_memory_pressure_blocks_admission_when_available(monkeypatch):
    monkeypatch.setattr("app.core.admission_controller.sample_system",lambda:{"ram_percent":10,"gpu_memory_used_gb":7.2,"gpu_memory_total_gb":8.0})
    gate=AdmissionController(1,max_gpu_memory_percent=85)
    allowed,reason=await gate.is_eligible()
    assert not allowed and "whole-device GPU memory pressure" in reason
