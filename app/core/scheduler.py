"""Deterministic dispatch ordering for FIFO, SJF, priority, and RAADS."""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Iterable

POLICIES = ("fifo", "sjf", "priority", "raads")
POLICY_ALIASES = {"adaptive": "raads"}


class Scheduler:
    """Order requests and expose the inputs used for every RAADS decision.

    Throughput is measured in generated tokens/second. Until an observation is
    available, ``fallback_throughput_tps`` gives a transparent configurable
    estimate. A hard starvation threshold complements bounded normalized age.
    """

    def __init__(
        self,
        policy: str = "raads",
        aging_seconds: float = 30.0,
        starvation_seconds: float = 300.0,
        fallback_throughput_tps: float = 20.0,
        time_weight: float = 0.02,
        aging_weight: float = 2.0,
        urgency_weight: float = 2.0,
        epsilon: float = 0.01,
        historical_throughput_tps: float | None = None,
    ):
        policy = POLICY_ALIASES.get(policy, policy)
        if policy not in POLICIES:
            raise ValueError(f"Unknown policy: {policy}")
        if aging_seconds <= 0 or starvation_seconds <= 0 or fallback_throughput_tps <= 0 or epsilon <= 0:
            raise ValueError("scheduler timing, throughput, and epsilon values must be positive")
        if min(time_weight, aging_weight, urgency_weight) < 0:
            raise ValueError("scheduler weights cannot be negative")
        self.policy = policy
        self.aging_seconds = float(aging_seconds)
        self.starvation_seconds = float(starvation_seconds)
        self.fallback_throughput_tps = float(fallback_throughput_tps)
        self.time_weight = float(time_weight)
        self.aging_weight = float(aging_weight)
        self.urgency_weight = float(urgency_weight)
        self.epsilon = float(epsilon)
        self.throughput_tps = historical_throughput_tps if historical_throughput_tps and historical_throughput_tps > 0 else None
        self.throughput_observations = 0

    @property
    def estimate_source(self) -> str:
        return "historical throughput" if self.throughput_tps else "fallback throughput"

    def record_observation(self, tokens_per_second: float | None) -> None:
        """Update a bounded EWMA from a real successful inference measurement."""
        if tokens_per_second is None or not math.isfinite(tokens_per_second) or tokens_per_second <= 0:
            return
        if self.throughput_tps is None:
            self.throughput_tps = float(tokens_per_second)
        else:
            self.throughput_tps = 0.8 * self.throughput_tps + 0.2 * float(tokens_per_second)
        self.throughput_observations += 1

    def estimate_execution_seconds(self, request) -> float:
        throughput = self.throughput_tps or self.fallback_throughput_tps
        tokens = max(1, int(request.input_tokens)) + max(1, int(request.estimated_output_tokens))
        return tokens / throughput

    @staticmethod
    def _wait_seconds(request, now: datetime) -> float:
        submitted = request.submitted_at
        if submitted.tzinfo is None:
            submitted = submitted.replace(tzinfo=timezone.utc)
        return max(0.0, (now - submitted).total_seconds())

    def explain(self, request, now: datetime | None = None) -> dict:
        now = now or datetime.now(timezone.utc)
        wait_seconds = self._wait_seconds(request, now)
        estimate_seconds = self.estimate_execution_seconds(request)
        age = wait_seconds / (wait_seconds + self.aging_seconds) if wait_seconds else 0.0
        deadline_ms = getattr(request, "deadline_ms", None)
        if deadline_ms is None:
            urgency = 0.0
            slack_ms = None
        else:
            elapsed_ms = wait_seconds * 1000
            estimate_ms = estimate_seconds * 1000
            slack_ms = float(deadline_ms) - elapsed_ms - estimate_ms
            urgency = min(1.0, max(0.0, 1.0 - max(0.0, slack_ms) / (float(deadline_ms) + estimate_ms)))
        inverse_time = 1.0 / (estimate_seconds + self.epsilon)
        score = self.time_weight * inverse_time + self.aging_weight * age + self.urgency_weight * urgency
        if wait_seconds >= self.starvation_seconds:
            reason = f"Starvation guard: waiting {wait_seconds:.1f}s reached {self.starvation_seconds:.1f}s."
        else:
            reason = (
                f"RAADS score {score:.4f}: execution-time contribution {self.time_weight * inverse_time:.4f}, "
                f"aging contribution {self.aging_weight * age:.4f}, urgency contribution {self.urgency_weight * urgency:.4f}."
            )
        return {
            "request_id": request.request_id,
            "estimated_execution_time_seconds": estimate_seconds,
            "estimate_source": self.estimate_source,
            "historical_throughput_tokens_per_second": self.throughput_tps,
            "waiting_time_seconds": wait_seconds,
            "aging_normalized": age,
            "deadline_urgency_normalized": urgency,
            "deadline_slack_ms": slack_ms,
            "score": score,
            "starvation_override": wait_seconds >= self.starvation_seconds,
            "reason": reason,
        }

    @staticmethod
    def _tie_key(request):
        submitted = request.submitted_at
        if submitted.tzinfo is None:
            submitted = submitted.replace(tzinfo=timezone.utc)
        return (submitted.timestamp(), request.request_id)

    def _key(self, request, now: datetime):
        tie = self._tie_key(request)
        if self.policy == "fifo":
            return tie
        if self.policy == "sjf":
            return (request.workload(), *tie)
        if self.policy == "priority":
            age = self._wait_seconds(request, now) / self.aging_seconds
            return (-(request.priority + age), *tie)
        info = self.explain(request, now)
        if info["starvation_override"]:
            return (0, *tie)
        return (1, -info["score"], *tie)

    def order(self, requests: Iterable, now: datetime | None = None) -> list:
        now = now or datetime.now(timezone.utc)
        return sorted(requests, key=lambda request: self._key(request, now))

    def choose(self, requests, now: datetime | None = None):
        ordered = self.order(requests, now)
        if not ordered:
            raise ValueError("cannot schedule an empty request collection")
        return ordered[0]

    def preview(self, requests, now: datetime | None = None) -> list[dict]:
        now = now or datetime.now(timezone.utc)
        ordered = self.order(requests, now)
        result = []
        for position, request in enumerate(ordered, start=1):
            detail = self.explain(request, now)
            detail.update(position=position, priority=request.priority, deadline_ms=request.deadline_ms)
            if self.policy != "raads":
                detail["reason"] = f"{self.policy.upper()} ordering; position {position} of {len(ordered)}."
            result.append(detail)
        return result
