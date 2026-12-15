"""API schemas and request lifecycle types."""
from __future__ import annotations
from datetime import datetime, timezone
from enum import StrEnum
from uuid import uuid4
from pydantic import BaseModel, Field


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class RequestStatus(StrEnum):
    PENDING = "PENDING"
    ADMITTED = "ADMITTED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"


class InferenceRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=100_000)
    task_type: str = "general"
    max_output_tokens: int = Field(default=256, ge=1, le=8192)
    estimated_output_tokens: int | None = Field(default=None, ge=1, le=8192)
    complexity_score: float | None = Field(default=None, ge=0, le=1)
    priority: int = Field(default=0, ge=0, le=10)
    required_quality: float = Field(default=0.5, ge=0, le=1)
    deadline_ms: int | None = Field(default=None, ge=1)
    temperature: float = Field(default=0.2, ge=0, le=2)
    model: str | None = Field(default=None, min_length=1, max_length=200)
    auto_route: bool = True
    latency_target_ms: int | None = Field(default=None, ge=1)


class QueuedRequest:
    """Mutable lifecycle object; created and owned by the queue manager."""
    def __init__(self, data: InferenceRequest):
        self.request_id = str(uuid4())
        self.prompt = data.prompt
        self.submitted_at = now_utc()
        self.task_type = data.task_type
        self.input_tokens = max(1, (len(data.prompt) + 3) // 4)
        self.max_output_tokens = data.max_output_tokens
        self.estimated_output_tokens = data.estimated_output_tokens or min(data.max_output_tokens, 128)
        self.complexity_score = data.complexity_score if data.complexity_score is not None else min(1.0, self.input_tokens / 2000)
        self.priority = data.priority
        self.required_quality = data.required_quality
        self.deadline_ms = data.deadline_ms
        self.temperature = data.temperature
        self.requested_model = data.model
        self.auto_route = data.auto_route
        self.latency_target_ms = data.latency_target_ms
        self.selected_model: str | None = None
        self.routing_reason: str | None = None
        self.status = RequestStatus.PENDING
        self.result: dict | None = None
        self.error: str | None = None
        self.cancel_event = None
        self.dispatched_at: datetime | None = None
        self.completed_at: datetime | None = None
        self.scheduling_explanation: dict | None = None
        self.admission_wait_reason: str | None = None
        self.admission_reason: str | None = None

    def workload(self) -> int:
        return self.input_tokens + self.estimated_output_tokens

    def to_dict(self) -> dict:
        return {"request_id": self.request_id, "prompt": self.prompt, "submitted_at": self.submitted_at.isoformat(),
                "task_type": self.task_type, "input_tokens": self.input_tokens, "max_output_tokens": self.max_output_tokens,
                "estimated_output_tokens": self.estimated_output_tokens, "complexity_score": self.complexity_score,
                "priority": self.priority, "required_quality": self.required_quality, "deadline_ms": self.deadline_ms,
                "requested_model": self.requested_model, "auto_route": self.auto_route, "latency_target_ms": self.latency_target_ms,
                "selected_model": self.selected_model, "status": self.status.value,
                "routing_reason": self.routing_reason,
                "result": self.result, "error": self.error,
                "scheduling_explanation": self.scheduling_explanation,
                "admission_wait_reason": self.admission_wait_reason,
                "admission_reason": self.admission_reason,
                "queue_wait_ms": ((self.dispatched_at-self.submitted_at).total_seconds()*1000 if self.dispatched_at else None)}


class RequestAccepted(BaseModel):
    request_id: str
    status: RequestStatus

