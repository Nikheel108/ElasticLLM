# QARA routing algorithm

QARA (Quality-Aware Resource-Adaptive routing) selects only identifiers reported by the live Ollama inventory. `app/core/model_router.py` applies this sequence for each queued request:

1. Reject a manual identifier that is not installed. A valid manual choice is used as requested.
2. If there is one available model, use it and record a single-model fallback reason.
3. Filter candidates by the configured `num_ctx` limit, any measured task quality score that falls below `required_quality`, and the optional latency target. When `required_quality` is above 0.5, models without a measured score are excluded. At the default 0.5 threshold, unknown quality is allowed and assigned a neutral score; it is never represented as a measured result.
4. Estimate latency from observed output tokens per second and backend timing overhead when available. Otherwise use measured average backend duration; if no history exists, use the transparent fallback estimate of 100 ms per estimated output token. This fallback is a scheduling heuristic, not a benchmark result.
5. Score candidates with configured quality, latency, and resource weights. Quality is a measured task-specific score when available, or neutral 0.5 when allowed but unknown. Latency is normalized among viable candidates. Resource fit uses benchmark-observed system GPU memory when available; current CPU, RAM, and GPU pressure is sampled and included in the recorded decision context. Missing telemetry is not fabricated.
6. Select the highest score, preferring the configured default only for a tie, and persist the model and full explanation in `routing_decisions`.

Weights are `qara_quality_weight`, `qara_latency_weight`, and `qara_resource_weight` in `config/settings.yaml` or their `ELASTICLLM_` environment overrides. Defaults are 0.55, 0.30, and 0.15. The weights are independently applied and need not sum to one.

QARA does not infer that a larger parameter count means better answers. Size and family are informational metadata; quality preference is based only on stored evaluation scores. Benchmark system GPU memory is whole-device telemetry and may include other processes, so it is a coarse resource observation, not per-model allocation. When no suitable model remains, the request fails with a reason rather than silently selecting an unsuitable identifier.
