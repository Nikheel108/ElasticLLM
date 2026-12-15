# ElasticLLM

**ElasticLLM: An Adaptive, Resource-Aware Parallel LLM Inference and Serving Platform** is a local-first inference gateway and semester-one scheduling research prototype. Requests enter a bounded in-memory queue, a scheduling policy chooses dispatch order, resource-aware admission gates execution, and an async Ollama client performs local generation. QARA can select from models discovered through Ollama. SQLite stores request outcomes, routing decisions, experiment results, and telemetry. The default configured model is `qwen2.5:1.5b`.

## Windows setup

Requirements: Windows 11, Python 3.12, Ollama installed locally, and a model already downloaded if inference is wanted. Setup never downloads a model. From PowerShell in this directory:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\setup_windows.ps1
```

If `python` is not on PATH, use the virtual environment executable directly:

```powershell
.\.venv\Scripts\python.exe run.py
```

Open `http://127.0.0.1:8000/docs` for the API. Start the dashboard in another PowerShell window:

```powershell
.\.venv\Scripts\streamlit.exe run dashboard\app.py --server.address 127.0.0.1
```

The API binds to loopback only. Open `http://127.0.0.1:8501` for the dashboard. Configuration is in `config/settings.yaml`; environment overrides use the `ELASTICLLM_` prefix. `.env` is provided for convenience, but environment variables must be loaded by the shell or process manager.

### Dashboard

The dashboard is a local research console with six views:

- **Overview** shows API and backend health, request counts, policy and worker settings, recent resource telemetry, recent inference runs, and compact GPU/Ollama loaded-model status. Device GPU readings describe the whole device, not individual requests.
- **Scheduling** shows current policy and queue order, RAADS execution estimates, waiting time, deadline urgency, score explanations, resource admission state, and measured comparisons.
- **Requests** submits prompts, checks request status and output, and cancels requests that are still pending.
- **Experiments** runs seeded scheduling-policy comparisons or model-routing comparisons. Routing runs support automatic QARA selection, one fixed model, and fixed-model baselines on the same seeded prompts. Results include request-level model choices, reasons, distribution, and switches in execution order.
- **Resources** displays host CPU, RAM, and available GPU telemetry alongside worker and queue state.
- **Models** lists installed Ollama models, shows measured comparisons and routing history, and provides sequential model benchmarking.

The dashboard reads live status from the API and historical records from `results/elasticllm.db`. It shows an unavailable or empty state when the API, database, or measurements are not available. Set `ELASTICLLM_API_URL` to point it at a different API address; the default is `http://127.0.0.1:8000`.

After updating the application, stop and restart the API process with `Ctrl+C` and `.\.venv\Scripts\python.exe run.py`. This is required for backend changes to take effect. Then refresh the dashboard page.

The API server runs with auto-reload disabled. Restart it after backend code changes to load new endpoints and initialize added SQLite tables; restarting Streamlit alone does not update the API process.

## Quick start and API

```powershell
.\.venv\Scripts\python.exe scripts\check_environment.py
.\.venv\Scripts\python.exe scripts\test_ollama.py
```

Submit a request; the API returns immediately with an ID:

```powershell
$body = @{ prompt = "Explain adaptive scheduling in two paragraphs."; max_output_tokens = 128; priority = 2 } | ConvertTo-Json
$accepted = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/requests -ContentType "application/json" -Body $body
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/requests/$($accepted.request_id)"
```

Other endpoints include `/health`, `/system/status`, `/api/v1/queue`, `/api/v1/metrics`, `/api/v1/models`, and `/api/v1/policies`. Queue capacity is bounded; overload returns HTTP 429. Request cancellation is supported only while pending.

Model-routing experiments are available at `POST /api/v1/experiments/model-routing/run` and are easiest to configure from **Experiments → Model Routing Comparison**. The request supports `mode` (`automatic`, `fixed`, or `baselines`), `models`, `count`, `arrival_rate`, `scenario`, and `seed`. Automatic mode uses QARA per request. Fixed and baseline modes use selected installed models. The experiment leaves the active scheduling policy unchanged. With the default one worker, requests run sequentially. Results and request history appear under **Model Routing Results** and are stored in SQLite.

The Models page also offers a sequential Ollama benchmark through `POST /api/v1/models/benchmark?seed=42`. It runs the same small prompt suite on each installed model and records observed latency, token counts, available system telemetry, and labeled answer-quality scores. TTFT is unavailable with the non-streaming Ollama API. Benchmark outputs do not establish model superiority; run the benchmark on the target machine before comparing results.

## Scheduling and admission

Policies are `fifo`, `sjf`, `priority`, and `raads`. The old `adaptive` name remains a compatibility alias for RAADS.

- **FIFO** dispatches the oldest request first.
- **SJF** dispatches the request with the smallest estimated token workload.
- **Priority** orders by declared priority plus aging.
- **RAADS (Resource-Aware Aging and Deadline Scheduler)** scores inverse estimated execution time, normalized waiting age, and normalized deadline urgency. It uses historical output throughput when available, otherwise a configurable 20-token/s fallback. A starvation guard promotes requests that reach the configured wait threshold.

RAADS weights, fallback throughput, aging, and starvation settings are configurable in `config/settings.yaml` or with the `ELASTICLLM_` environment prefix. The mathematical model and assumptions are in `docs/RAADS_MATHEMATICAL_MODEL.md`. Defaults allow one active inference with one worker and use conservative 85% RAM and whole-device GPU pressure limits. Concurrent HTTP requests do not guarantee parallel GPU execution; Ollama/backend batching and the GPU runtime determine actual device execution.

Admission uses the configured worker/concurrency cap plus best-effort system RAM and `nvidia-smi` thresholds. Requests stay pending while pressure or concurrency limits block admission; a full queue rejects new submissions with HTTP 429. GPU memory is system-wide and is not treated as per-request usage or exact Ollama KV-cache accounting. If GPU telemetry is missing, RAM and concurrency limits continue to apply. Wait and admission reasons are visible through the API and dashboard.

## Reproducible experiments

Start the backend, then in a second terminal:

```powershell
.\.venv\Scripts\python.exe scripts\run_experiment.py --count 100 --arrival-rate 1 --repetitions 3 --scenario mixed --seed 42
```

Or start an experiment through `POST /api/v1/experiments/run?count=100&arrival_rate=1&repetitions=3&scenario=mixed&seed=42`. Scenarios are `short`, `long`, `mixed`, `priorities`, `deadlines`, `burst`, `overload`, and `recovery`. The dashboard provides these controls. A single campaign is allowed at a time so the shared live scheduler state cannot be changed by overlapping policy comparisons. Every policy receives the same seeded request trace for each repetition.

Reports include mean, median, p95 and p99 response time, mean queue wait, throughput, deadline success, starvation incidents, Jain fairness, and CPU/RAM/GPU measurements when available. Fairness is Jain's index over per-request service efficiency `1 / (1 + queue_wait_seconds)`. Repeated trials include mean and sample standard deviation; missing measurements remain unavailable. Results are actual local-inference observations and may vary with runtime load. Output is written to `results/experiment_summary.csv` and `results/experiment_requests.csv`. Follow the protocol in `docs/SEMESTER_1_EXPERIMENTS.md`; [results](docs/SEMESTER_1_RESULTS.md) are not claimed until collected on the target machine.

## Tests and data

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

SQLite is stored at `results/elasticllm.db`. Tables hold requests, inference runs, routing and admission decisions, telemetry, and experiment runs. Generated workload scenarios are available in `app/experiments/workload_generator.py`.

## Architecture and limitations

The core modules separate API, queue, scheduler, admission controller, model router, workers, backend, monitoring, persistence, and experiment evaluation. The Ollama adapter uses non-streaming `/api/generate`; TTFT is therefore `null`. Token counts are approximate before inference; Ollama-reported values are used when present. QARA uses installed Ollama models and measured history when available; absent quality data is not presented as a model accuracy result. GPU metrics are whole-device telemetry, not request-level attribution. The queue is in memory and does not survive process restarts. RAADS is a heuristic estimator and no performance improvement is claimed without collected experiments.

Multi-model discovery, QARA routing, sequential model benchmarks, and quality scoring are documented in [multi-model routing](docs/MULTI_MODEL_ROUTING.md), [QARA algorithm](docs/QARA_ALGORITHM.md), and [model benchmarks](docs/MODEL_BENCHMARKS.md).

See [RAADS design and repository audit](docs/RAADS_DESIGN.md), [mathematical model](docs/RAADS_MATHEMATICAL_MODEL.md), [semester-one experiment protocol](docs/SEMESTER_1_EXPERIMENTS.md), and [results](docs/SEMESTER_1_RESULTS.md). Future work includes durable queue recovery, streaming Ollama responses with true TTFT measurement, and evaluation against recorded workload traces.
