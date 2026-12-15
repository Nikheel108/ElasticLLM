# Multi-model registry and routing

ElasticLLM keeps FastAPI, the request queue and scheduler, SQLite, Streamlit, and Ollama as its serving path. Startup and explicit refresh query Ollama's `GET /api/tags`; only reported model identifiers are made available for routing. No model is downloaded automatically.

## Model registry

`app/routing/model_registry.py` normalizes the local Ollama inventory into records with identifier, family, known parameter size and quantization, configured context length, byte size, modified time, availability, per-model observed latency and throughput, measured quality scores, and system resource observations. Unknown fields stay null. Context length is the configured `model_context_length` sent to Ollama as `num_ctx` (4096 by default), unless discovery supplies a value.

The registry combines the current inventory with SQLite history. Inference runs record the Ollama backend duration and output throughput by the returned model identifier. Benchmark quality scores are stored in `model_quality_evaluations`, separate from timing rows in `model_benchmark_runs`. An unavailable Ollama service is reported as an error and cached models are marked unavailable for selection.

## Request controls and API

- `GET /api/v1/models` refreshes the inventory and returns available identifiers and metadata.
- `POST /api/v1/models/refresh` explicitly refreshes it.
- `PUT /api/v1/models/default` updates the runtime tie-break default. It is not written to YAML; set `ELASTICLLM_DEFAULT_MODEL` or `config/settings.yaml` to retain it across restarts.
- `POST /api/v1/requests` accepts `auto_route` (default `true`), `model` for manual routing, and optional `latency_target_ms`.
- `GET /api/v1/models/routing-decisions` returns persisted candidate decisions.
- `GET /api/v1/models/comparison` summarizes measured backend latency and throughput.
- `POST /api/v1/models/benchmark?seed=42` runs the same fixed suite sequentially on every installed model.

The Requests page offers an automatic-routing toggle and an installed-model selector. The Models page shows inventory, the runtime default, manual refresh, comparison data, persisted decision reasons, and a sequential benchmark control. Model lifecycle is controlled with `model_keep_alive` (`5m` by default); set it to `0` to request unloading after each generation. `model_context_length` configures Ollama's `num_ctx`.

## Execution and compatibility

The existing `/api/v1/requests` response and lifecycle remain asynchronous. Each worker refreshes the inventory before routing and passes the selected Ollama identifier to the existing adapter. The default worker and concurrency limits remain one, so model benchmarking and normal benchmark execution do not intentionally run different models concurrently. SQLite initialization adds columns and tables in place; existing request and scheduler records are retained.

TTFT remains null because generation uses Ollama's non-streaming API. API health does not require that a model is installed, but inference reports a clear failure if there is no available candidate. Manual requests for an absent model fail with an explicit error. A single installed model is selected with an explicit single-model fallback reason.
