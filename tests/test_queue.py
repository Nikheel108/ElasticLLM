import pytest
from datetime import timedelta
from app.core.queue_manager import QueueManager, QueueFullError
from app.schemas import InferenceRequest
from app.core.scheduler import Scheduler

@pytest.mark.asyncio
async def test_queue_insertion_and_retrieval():
    queue=QueueManager(2); item=await queue.submit(InferenceRequest(prompt="hello"))
    assert await queue.get(item.request_id) is item
    assert len(await queue.queue_snapshot())==1
@pytest.mark.asyncio
async def test_queue_limit_and_safe_cancel():
    queue=QueueManager(1); item=await queue.submit(InferenceRequest(prompt="hello"))
    with pytest.raises(QueueFullError): await queue.submit(InferenceRequest(prompt="second"))
    assert await queue.cancel(item.request_id)
@pytest.mark.asyncio
async def test_dispatch_removes_exactly_once():
    queue=QueueManager(2); item=await queue.submit(InferenceRequest(prompt="hello"))
    assert await queue.next(Scheduler("fifo")) is item
    assert not await queue.queue_snapshot()

@pytest.mark.asyncio
async def test_ordered_snapshot_uses_the_active_scheduler():
    queue=QueueManager(3)
    old=await queue.submit(InferenceRequest(prompt="first",estimated_output_tokens=200))
    short=await queue.submit(InferenceRequest(prompt="x",estimated_output_tokens=1))
    short.submitted_at=old.submitted_at+timedelta(seconds=1)
    assert (await queue.ordered_snapshot(Scheduler("sjf")))[0] is short
    assert (await queue.ordered_snapshot(Scheduler("fifo")))[0] is old
