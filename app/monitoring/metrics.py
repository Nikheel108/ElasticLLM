"""Request metrics aggregation."""
from __future__ import annotations
import statistics
class Metrics:
    def __init__(self): self._lock = __import__("asyncio").Lock(); self.records: list[dict] = []
    async def add(self, row: dict):
        async with self._lock: self.records.append(row)
    async def snapshot(self):
        async with self._lock: return list(self.records)
    async def summary(self):
        async with self._lock: rows = list(self.records)
        latencies=[r["end_to_end_ms"] for r in rows if r.get("success") and r.get("end_to_end_ms") is not None]
        return {"total":len(rows), "succeeded":sum(bool(r.get("success")) for r in rows), "failed":sum(not r.get("success") for r in rows),
                "mean_latency_ms":statistics.mean(latencies) if latencies else None,
                "p95_latency_ms":sorted(latencies)[min(len(latencies)-1, int(.95*len(latencies)))] if latencies else None}
