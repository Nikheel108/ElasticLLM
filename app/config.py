"""Application configuration loaded from environment and optional YAML."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class Settings:
    ollama_url: str = "http://127.0.0.1:11434"
    default_model: str = "qwen2.5:1.5b"
    scheduling_policy: str = "raads"
    worker_count: int = 1
    max_concurrency: int = 1
    max_queue_size: int = 500
    request_timeout: float = 180.0
    max_output_tokens: int = 512
    database_path: str = "results/elasticllm.db"
    telemetry_interval: float = 5.0
    max_ram_percent: float = 85.0
    max_gpu_memory_percent: float = 85.0
    dashboard_port: int = 8501
    max_queue_wait: float = 300.0
    scheduler_aging_seconds: float = 30.0
    scheduler_starvation_seconds: float = 300.0
    scheduler_fallback_throughput_tps: float = 20.0
    scheduler_time_weight: float = 0.02
    scheduler_aging_weight: float = 2.0
    scheduler_urgency_weight: float = 2.0
    qara_quality_weight: float = 0.55
    qara_latency_weight: float = 0.30
    qara_resource_weight: float = 0.15
    model_keep_alive: str = "5m"
    model_context_length: int = 4096

    def __post_init__(self):
        if self.worker_count < 1 or self.max_concurrency < 1 or self.max_queue_size < 1:
            raise ValueError("worker_count, max_concurrency and max_queue_size must be positive")
        if self.request_timeout <= 0 or self.telemetry_interval <= 0:
            raise ValueError("request_timeout and telemetry_interval must be positive")
        if self.model_context_length < 1:
            raise ValueError("model_context_length must be positive")
        if self.scheduling_policy not in {"fifo", "sjf", "priority", "adaptive", "raads"}:
            raise ValueError(f"Unsupported scheduling policy: {self.scheduling_policy}")
        if min(self.scheduler_aging_seconds, self.scheduler_starvation_seconds, self.scheduler_fallback_throughput_tps) <= 0:
            raise ValueError("scheduler timing and fallback throughput settings must be positive")
        if min(self.scheduler_time_weight, self.scheduler_aging_weight, self.scheduler_urgency_weight, self.qara_quality_weight, self.qara_latency_weight, self.qara_resource_weight) < 0:
            raise ValueError("scheduler weights cannot be negative")
        if not 0 < self.max_ram_percent <= 100 or not 0 < self.max_gpu_memory_percent <= 100:
            raise ValueError("RAM and GPU pressure thresholds must be within (0, 100]")

    @classmethod
    def load(cls, path: str | Path = "config/settings.yaml") -> "Settings":
        values: dict[str, object] = {}
        config_path = Path(path)
        if config_path.exists():
            try:
                import yaml
                loaded = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
                if isinstance(loaded, dict):
                    values.update(loaded)
            except ImportError:
                pass
        fields = cls.__dataclass_fields__
        for key in fields:
            env_key = f"ELASTICLLM_{key.upper()}"
            if env_key in os.environ:
                values[key] = os.environ[env_key]
        ints = {"worker_count", "max_concurrency", "max_queue_size", "max_output_tokens", "dashboard_port", "model_context_length"}
        floats = {"request_timeout", "telemetry_interval", "max_ram_percent", "max_gpu_memory_percent", "max_queue_wait",
                  "scheduler_aging_seconds", "scheduler_starvation_seconds", "scheduler_fallback_throughput_tps",
                  "scheduler_time_weight", "scheduler_aging_weight", "scheduler_urgency_weight",
                  "qara_quality_weight", "qara_latency_weight", "qara_resource_weight"}
        for key, value in list(values.items()):
            if key in ints:
                values[key] = int(value)
            elif key in floats:
                values[key] = float(value)
        return cls(**{k: v for k, v in values.items() if k in fields})


settings = Settings.load()
