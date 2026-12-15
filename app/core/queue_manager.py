"""Synchronized request registry and pending queue."""
from __future__ import annotations
import asyncio
from app.schemas import InferenceRequest, QueuedRequest, RequestStatus

class QueueFullError(Exception): pass
class QueueManager:
    def __init__(self, max_size: int):
        self.max_size = max_size
        self.pending: list[QueuedRequest] = []
        self.requests: dict[str, QueuedRequest] = {}
        self.lock = asyncio.Lock()
        self.changed = asyncio.Condition(self.lock)

    async def submit(self, data: InferenceRequest) -> QueuedRequest:
        async with self.changed:
            if len(self.pending) >= self.max_size: raise QueueFullError("Request queue is full")
            req = QueuedRequest(data)
            self.requests[req.request_id] = req
            self.pending.append(req)
            self.changed.notify_all()
            return req

    async def next(self, scheduler, admission=None) -> QueuedRequest:
        while True:
            async with self.changed:
                while not self.pending:
                    await self.changed.wait()
                req = scheduler.choose(self.pending)
            reserved = False
            if admission is not None:
                admitted, reason = await admission.try_acquire()
                if not admitted:
                    req.admission_wait_reason = reason
                    await admission.record_wait(req.request_id,reason)
                    async with self.changed:
                        try: await asyncio.wait_for(self.changed.wait(), timeout=0.5)
                        except asyncio.TimeoutError: pass
                    continue
                reserved = True
            try:
                async with self.changed:
                    if req not in self.pending or scheduler.choose(self.pending) is not req:
                        continue
                    req.scheduling_explanation = scheduler.explain(req)
                    req.admission_wait_reason = None
                    req.admission_reason = reason if admission is not None else None
                    self.pending.remove(req)
                    req.status = RequestStatus.ADMITTED
                    reserved = False
                    return req
            finally:
                if reserved:
                    await admission.release()

    async def get(self, request_id: str) -> QueuedRequest | None:
        async with self.lock: return self.requests.get(request_id)
    async def snapshot(self) -> list[QueuedRequest]:
        async with self.lock: return list(self.requests.values())
    async def queue_snapshot(self) -> list[QueuedRequest]:
        async with self.lock: return list(self.pending)
    async def ordered_snapshot(self, scheduler) -> list[QueuedRequest]:
        async with self.lock: return scheduler.order(self.pending)
    async def cancel(self, request_id: str) -> bool:
        async with self.lock:
            req = self.requests.get(request_id)
            if not req or req.status is not RequestStatus.PENDING: return False
            if req in self.pending: self.pending.remove(req)
            req.status = RequestStatus.FAILED; req.error = "Cancelled by client"; return True
