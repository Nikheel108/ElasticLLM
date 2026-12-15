from __future__ import annotations
from dataclasses import dataclass
from typing import Protocol

@dataclass(slots=True)
class GenerationResult:
    text: str
    model: str
    prompt_tokens: int | None
    generated_tokens: int | None
    prompt_eval_duration_ms: float | None
    generation_duration_ms: float | None
    backend_duration_ms: float
    ttft_ms: float | None = None

class InferenceBackend(Protocol):
    async def generate(self, prompt: str, model: str, max_tokens: int, temperature: float) -> GenerationResult: ...
    async def is_available(self) -> bool: ...
