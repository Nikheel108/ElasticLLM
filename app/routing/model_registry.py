"""Dynamic Ollama model inventory and measured model metadata."""
from __future__ import annotations

import re
from datetime import datetime, timezone


def _parameter_size(details: dict, name: str) -> str | None:
    family = details.get("parameter_size")
    if family:
        return str(family)
    match = re.search(r"(?:^|[-:])([0-9]+(?:\.[0-9]+)?b)(?:[-:]|$)", name.lower())
    return match.group(1) if match else None


def normalize_models(payload: dict, history: dict[str, dict] | None = None) -> list[dict]:
    """Convert /api/tags response entries into stable registry records."""
    history = history or {}
    records = []
    for item in payload.get("models", []):
        name = item.get("name") or item.get("model")
        if not name:
            continue
        details = item.get("details") or {}
        prior = history.get(name, {})
        records.append({
            "identifier": name,
            "name": name,
            "family": details.get("family") or name.split(":", 1)[0].split("-", 1)[0],
            "parameter_size": _parameter_size(details, name),
            "quantization": details.get("quantization_level"),
            "context_length": details.get("context_length"),
            "size_bytes": item.get("size"),
            "size": item.get("size"),
            "modified_at": item.get("modified_at"),
            "available": True,
            "average_latency_ms": prior.get("average_latency_ms"),
            "output_tokens_per_second": prior.get("output_tokens_per_second"),
            "quality_scores": prior.get("quality_scores", {}),
            "resource_observations": prior.get("resource_observations", {}),
        })
    return records


class ModelRegistry:
    def __init__(self, database=None, context_length: int | None = None):
        self.database = database
        self.context_length=context_length
        self._models: dict[str, dict] = {}
        self.last_refreshed: str | None = None
        self.error: str | None = None

    def refresh(self, payload: dict) -> list[dict]:
        history = self.database.model_history() if self.database else {}
        self._models = {row["identifier"]: row for row in normalize_models(payload, history)}
        for row in self._models.values():
            row["context_length"]=row["context_length"] or self.context_length
        self.last_refreshed = datetime.now(timezone.utc).isoformat()
        self.error = None
        return self.list_models()

    def mark_unavailable(self, error: str) -> None:
        self.error = error
        for row in self._models.values():
            row["available"] = False

    def list_models(self) -> list[dict]:
        return [dict(row) for row in self._models.values()]

    def get(self, identifier: str) -> dict | None:
        row = self._models.get(identifier)
        return dict(row) if row else None

    def identifiers(self) -> list[str]:
        return [name for name, row in self._models.items() if row["available"]]
