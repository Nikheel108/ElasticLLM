"""Global resource-aware execution gate with an explicit wait policy."""
from __future__ import annotations

import asyncio
from app.monitoring.system_monitor import sample_system


class AdmissionController:
    def __init__(self, max_concurrency: int, max_ram_percent: float = 85, max_gpu_memory_percent: float = 85, database=None):
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be positive")
        self.max_concurrency = max_concurrency
        self.max_ram_percent = max_ram_percent
        self.max_gpu_memory_percent = max_gpu_memory_percent
        self.active = 0
        self.lock = asyncio.Lock()
        self.last_telemetry: dict = {}
        self.last_reason = "No admission check has run yet."
        self.database = database
        self._wait_recorded: set[str] = set()

    async def record_wait(self, request_id: str, reason: str) -> None:
        async with self.lock:
            if request_id in self._wait_recorded:
                return
            self._wait_recorded.add(request_id)
        if self.database is not None:
            await asyncio.to_thread(self.database.save_admission,request_id,False,reason)

    async def _evaluate(self, telemetry: dict) -> tuple[bool, str, int]:
        async with self.lock:
            active = self.active
            if active >= self.max_concurrency:
                return False, "Waiting: maximum active inference concurrency reached.", active
            ram = telemetry.get("ram_percent")
            if ram is not None and ram >= self.max_ram_percent:
                return False, f"Waiting: host RAM pressure {ram:.1f}% reached the {self.max_ram_percent:.1f}% threshold.", active
            used = telemetry.get("gpu_memory_used_gb")
            total = telemetry.get("gpu_memory_total_gb")
            if used is not None and total and used / total * 100 >= self.max_gpu_memory_percent:
                pressure = used / total * 100
                return False, f"Waiting: whole-device GPU memory pressure {pressure:.1f}% reached the {self.max_gpu_memory_percent:.1f}% threshold.", active
            note = "GPU telemetry unavailable; continuing with RAM and concurrency limits." if used is None or not total else "Global resource thresholds are within limits."
            self.active += 1
            return True, f"Admitted: within concurrency and RAM limits. {note}", active

    async def acquire(self):
        """Wait until global limits allow one active inference, then reserve it."""
        while True:
            telemetry = await asyncio.to_thread(sample_system)
            allowed, reason, _ = await self._evaluate(telemetry)
            self.last_telemetry = telemetry
            self.last_reason = reason
            if allowed:
                return True, reason
            await asyncio.sleep(0.5)

    async def try_acquire(self):
        """Atomically reserve capacity if the current global sample permits it."""
        telemetry = await asyncio.to_thread(sample_system)
        allowed, reason, _ = await self._evaluate(telemetry)
        self.last_telemetry = telemetry
        self.last_reason = reason
        return allowed, reason

    async def is_eligible(self):
        """Report whether the gate currently has room without reserving it."""
        telemetry = await asyncio.to_thread(sample_system)
        async with self.lock:
            active = self.active
        ram = telemetry.get("ram_percent")
        used = telemetry.get("gpu_memory_used_gb")
        total = telemetry.get("gpu_memory_total_gb")
        if active >= self.max_concurrency:
            return False, "Waiting: maximum active inference concurrency reached."
        if ram is not None and ram >= self.max_ram_percent:
            return False, f"Waiting: host RAM pressure {ram:.1f}% reached the {self.max_ram_percent:.1f}% threshold."
        if used is not None and total and used / total * 100 >= self.max_gpu_memory_percent:
            return False, f"Waiting: whole-device GPU memory pressure {used / total * 100:.1f}% reached the {self.max_gpu_memory_percent:.1f}% threshold."
        return True, "Eligible; GPU telemetry missing, using RAM and concurrency safety limits." if used is None or not total else "Eligible; global resource limits are within bounds."

    async def release(self):
        async with self.lock:
            self.active = max(0, self.active - 1)

    async def status(self):
        telemetry = await asyncio.to_thread(sample_system)
        async with self.lock:
            active = self.active
        ram = telemetry.get("ram_percent")
        used = telemetry.get("gpu_memory_used_gb")
        total = telemetry.get("gpu_memory_total_gb")
        reason = "Eligible for admission."
        eligible = True
        if active >= self.max_concurrency:
            eligible, reason = False, "Waiting: maximum active inference concurrency reached."
        elif ram is not None and ram >= self.max_ram_percent:
            eligible, reason = False, f"Waiting: host RAM pressure {ram:.1f}% reached the {self.max_ram_percent:.1f}% threshold."
        elif used is not None and total and used / total * 100 >= self.max_gpu_memory_percent:
            eligible, reason = False, f"Waiting: whole-device GPU memory pressure {used / total * 100:.1f}% reached the {self.max_gpu_memory_percent:.1f}% threshold."
        elif used is None or not total:
            reason = "Eligible: GPU telemetry unavailable; RAM and concurrency limits remain active."
        return {"active": active, "max_concurrency": self.max_concurrency, "eligible": eligible, "reason": reason,
                "max_ram_percent": self.max_ram_percent, "max_gpu_memory_percent": self.max_gpu_memory_percent,
                "telemetry": telemetry, "gpu_memory_scope": "whole device; not per-request attribution"}
