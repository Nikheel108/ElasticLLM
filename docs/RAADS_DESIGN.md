# RAADS Design and Repository Audit

## Purpose

RAADS (Resource-Aware Aging and Deadline Scheduler) is the scheduling policy for the ElasticLLM semester-one prototype. It orders requests in the existing bounded queue using an explainable score that combines estimated execution time, waiting time, and deadline urgency. The existing admission controller remains responsible for global resource safety; RAADS does not interpret global GPU telemetry as per-request memory use.

## Repository audit before implementation

The existing codebase already contains the following pieces, which this work extends rather than replaces:

| Area | Existing implementation | Semester-one gap |
| --- | --- | --- |
| Request/API | `app/schemas.py`, `app/api/routes.py` accept prompt, output-token estimate, priority, and optional relative deadline | No stable scheduling estimate/score explanation in the API |
| Queue | `app/core/queue_manager.py` owns a bounded in-memory queue and request registry; full submissions return HTTP 429 | Dequeued work can wait inside admission, making the visible queue differ from work awaiting resources |
| Scheduling | `app/core/scheduler.py` has FIFO, SJF, priority, and a former `adaptive` score | Former score lacks historical throughput and has an incorrect deadline-slack interpretation; no documented tie rule |
| Admission | `app/core/admission_controller.py` gates on active concurrency, RAM, and optional whole-device GPU memory | No explicit decision/status API for resource pressure and no request-specific memory claim |
| Execution | `app/core/worker_manager.py` invokes Ollama and records request outcomes | Measured throughput is not fed back to the scheduler |
| Persistence | `app/storage/database.py` stores requests, inference runs, decisions, telemetry, and experiment summaries in SQLite | No direct historical throughput helper or scheduling decision columns |
| Workloads | `app/experiments/workload_generator.py` creates a seeded synthetic stream | Patterns are limited; deadlines, bursts, overload/recovery scenarios need explicit reusable definitions |
| Experiments | `app/experiments/runner.py` runs each policy against one generated trace and stores summaries | Existing metrics lack variability, starvation and utilization summaries; shared live service state complicates isolation |
| Dashboard | `dashboard/app.py` shows Overview, Requests, Experiments, and Resources | Needs an explainable scheduling view and RAADS comparison metrics |
| Tests | Existing tests cover basic scheduling, queue bounds, admission, workers, evaluator, and API | Need direct tests for RAADS scoring, deadlines, estimator fallback, deterministic replay, pressure, and metric math |

## Policy set and compatibility

The four experiment policies are `fifo`, `sjf`, `priority`, and `raads`. The former policy name `adaptive` remains a compatibility alias for `raads` when loading old configuration or calling older clients; new status and comparison output use the canonical name `raads`.

All policies use the same `QueueManager`, request schema, seeded workload trace, and admission controller. Policy-specific decisions affect dequeue order only.

## RAADS selection

For request *i*, select the maximum score:

`Score(i) = w1 / (EstimatedTime(i) + epsilon) + w2 * Aging(i) + w3 * Urgency(i)`

Detailed time units, normalization, defaults, estimator behavior, starvation override, and limitations are specified in [RAADS mathematical model](RAADS_MATHEMATICAL_MODEL.md).

The score is accompanied by its components and the selected request's explanation. Equal scores are resolved by earliest submission timestamp, then lexicographically smallest request ID. Requests that exceed the configured starvation wait threshold are selected before ordinary score comparison, oldest first; this prevents a continuing stream of short or urgent requests from indefinitely bypassing an old request.

## Resource-aware admission

The scheduler orders work; admission decides whether execution may begin. Admission allows work only when the active count is below the configured maximum and observed RAM/GPU pressure is below configured thresholds. GPU pressure is a whole-device reading from `nvidia-smi`; it is a conservative global gate, not a per-request memory estimate. Missing GPU readings do not block admission by themselves; configured concurrency and RAM checks continue to apply. Work waits for admission after selection, and an API submission is rejected with HTTP 429 when the bounded pending queue is full.

The initial profile is conservative for an NVIDIA T1000-class 8 GB device: one worker, one active inference, queue capacity 500, and 85% global RAM/GPU pressure thresholds. These are guardrails for a prototype, not a hardware capacity guarantee.

## Explainability and observability

The scheduler preview API exposes the current queue order and each pending request's estimated execution time, wait age, deadline urgency, score, and component values. The selected request includes a human-readable reason. Admission status separately reports active/max workers, current telemetry, eligibility, and a wait reason. Persisted admission decisions retain the existing request-level reason field.

## Experiment discipline

The workload generator produces deterministic request traces from a fixed seed, including short, long, mixed, priority, deadline, burst, overload, and recovery patterns. Each policy receives the same trace for a repetition. Measurements come from completed requests and sampled host telemetry; no synthetic results are substituted for observations. Reports include per-repetition values and aggregate mean/standard deviation across repetitions. If GPU metrics are unavailable, they remain unavailable in the report.

The live Ollama experiment path exercises real requests and is subject to model/runtime nondeterminism. A separate deterministic simulator may be used for algorithm unit/replay comparisons, but simulator results must be identified as simulated and must not be presented as measured Ollama performance.

## Implementation stages

1. Audit current modules and add this design note.
2. Implement the scheduler score, estimator feedback, explanation, and deterministic ordering.
3. Integrate canonical RAADS policy and queue preview/order.
4. Make admission waits and pressure decisions visible and safe.
5. Expand seeded workload scenarios and experiment metrics/repetition reporting.
6. Add the scheduling and comparison dashboard view.
7. Add tests for policy, admission, replay, and metric correctness.
8. Run the complete test suite and report observed limitations without claiming unmeasured performance gains.

## Limitations

Execution time is predicted from token estimates and historical output throughput, not guaranteed. Output length and GPU contention vary. Whole-device GPU memory may include unrelated processes. The queue is in memory, the Ollama adapter is non-streaming, and TTFT remains unavailable. Experiment outcomes on a local GPU are not deterministic even when their input traces are.
