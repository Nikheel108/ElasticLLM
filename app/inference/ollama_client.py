"""Async client for Ollama's local HTTP API."""
from __future__ import annotations
import time
import httpx
from app.inference.base import GenerationResult

class OllamaError(RuntimeError):
    pass

class OllamaClient:
    def __init__(self, base_url: str, timeout: float = 180.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def is_available(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                return response.is_success
        except httpx.HTTPError:
            return False

    async def models(self) -> list[dict]:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                response.raise_for_status()
                return response.json().get("models", [])
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise OllamaError(f"Could not list Ollama models: {exc}") from exc

    async def running_models(self) -> list[dict]:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                response=await client.get(f"{self.base_url}/api/ps"); response.raise_for_status()
                return response.json().get("models",[])
        except (httpx.HTTPError,ValueError,KeyError) as exc:
            raise OllamaError(f"Could not inspect running Ollama models: {exc}") from exc

    async def generate(self, prompt: str, model: str, max_tokens: int, temperature: float, keep_alive: str | int | None = None, context_length: int | None = None) -> GenerationResult:
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(f"{self.base_url}/api/generate", json={
                    "model": model, "prompt": prompt, "stream": False,
                    "options": {"num_predict": max_tokens, "temperature": temperature, **({"num_ctx":context_length} if context_length else {})},
                    **({"keep_alive": keep_alive} if keep_alive is not None else {})})
                response.raise_for_status()
                body = response.json()
        except httpx.TimeoutException as exc:
            raise OllamaError(f"Ollama request timed out after {self.timeout:g}s") from exc
        except httpx.HTTPStatusError as exc:
            raise OllamaError(f"Ollama returned HTTP {exc.response.status_code}: {exc.response.text[:500]}") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise OllamaError(f"Ollama connection or response error: {exc}") from exc
        duration = (time.perf_counter() - started) * 1000
        return GenerationResult(text=body.get("response", ""), model=body.get("model", model),
            prompt_tokens=body.get("prompt_eval_count"), generated_tokens=body.get("eval_count"),
            prompt_eval_duration_ms=body.get("prompt_eval_duration", 0) / 1e6 if body.get("prompt_eval_duration") is not None else None,
            generation_duration_ms=body.get("eval_duration", 0) / 1e6 if body.get("eval_duration") is not None else None,
            backend_duration_ms=duration, ttft_ms=None)
