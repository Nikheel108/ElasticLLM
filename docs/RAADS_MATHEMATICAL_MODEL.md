# RAADS Mathematical Model

## Score

For each pending request `i`, RAADS computes:

```text
Score(i) = w1 / (EstimatedTime(i) + epsilon)
         + w2 * Aging(i)
         + w3 * Urgency(i)
```

The scheduler selects the request with the largest score. The implementation defaults are `w1=0.02`, `w2=2.0`, `w3=2.0`, and `epsilon=0.01` seconds. All values can be overridden by `ELASTICLLM_SCHEDULER_TIME_WEIGHT`, `ELASTICLLM_SCHEDULER_AGING_WEIGHT`, `ELASTICLLM_SCHEDULER_URGENCY_WEIGHT`, and the corresponding YAML keys in `config/settings.yaml`.

## Estimated execution time

```text
EstimatedTime(i) = (EstimatedInputTokens(i) + EstimatedOutputTokens(i)) / Throughput
```

The request schema estimates input tokens from prompt characters (approximately one token per four characters) and uses `estimated_output_tokens` when supplied, otherwise the smaller of the requested output limit and 128. Throughput is the mean measured output tokens/second from up to the 100 most recent successful persisted runs at startup. During service, RAADS updates its throughput with an EWMA: `new = 0.8 * previous + 0.2 * observed`. If no measurement exists, it uses the configured fallback of 20 tokens/second. The active estimate source and throughput appear in scheduler explanations.

Using generated-token throughput as a proxy for total input-plus-output execution is deliberately simple and transparent. Prompt evaluation rate may differ from generation rate, and prompt length may have nonlinear effects. This is an estimate, not an execution guarantee.

## Aging normalization and starvation guard

```text
Aging(i) = wait_seconds / (wait_seconds + aging_seconds)
```

This maps waiting time to `[0, 1)`, with `aging_seconds` controlling how quickly its contribution grows. To provide an actual starvation bound instead of relying only on a saturating score term, any request waiting at least `scheduler_starvation_seconds` (default 300 seconds) is selected ahead of ordinary scored requests; among guarded requests, the oldest submission wins.

## Deadline urgency normalization

`deadline_ms` is a relative deadline measured from submission. RAADS computes estimated slack:

```text
slack_ms = deadline_ms - elapsed_wait_ms - estimated_execution_time_ms
Urgency(i) = clamp(1 - max(slack_ms, 0) / (deadline_ms + estimated_execution_time_ms), 0, 1)
```

No deadline means urgency is zero and slack is unavailable. As a deadline approaches, estimated slack shrinks and urgency rises. Overdue requests receive urgency 1.0. This is a scheduling signal, not a promise that the deadline will be met.

## Tie-breaking

After comparing score (or the starvation guard), equal candidates are ordered by earliest `submitted_at`, followed by lexicographically smallest `request_id`. This provides stable deterministic tie-breaking for identical request state and the same scheduling time.

## Resource-aware admission boundary

RAADS ranks the pending queue. The separate admission controller reserves a slot only when active inference count is below `max_concurrency`, observed host RAM is below its threshold, and (if NVIDIA telemetry exists) whole-device GPU memory is below its threshold. If GPU readings are absent, RAM and concurrency checks still run. GPU utilization/memory are global observations; they are not attributed to a particular request or treated as that request's memory footprint. Requests remain pending while the gate is closed. A full pending queue rejects new API submissions with HTTP 429.

The conservative initial NVIDIA T1000-class profile uses one worker, one active inference, and 85% RAM/GPU pressure thresholds (with GPU checks only when telemetry is available). These are configurable safety margins, not measured capacity limits.

## Comparison policies

- **FIFO** orders by earliest submission timestamp, then request ID.
- **SJF** orders by the request's estimated token workload, then the FIFO tie rule.
- **Priority** orders by declared priority plus unbounded queue aging in `aging_seconds` units, then FIFO tie rule.
- **RAADS** combines inverse estimated time, normalized aging, and normalized deadline urgency, then applies the starvation guard and FIFO tie rule.

All policies share the queue, admission gate, request schema, and a fixed-seed workload trace during a comparison. RAADS differs from SJF by adding waiting-age and deadline signals; it differs from priority by considering estimated execution time and deadline slack; it differs from FIFO by allowing these workload and urgency signals to alter order.

## Assumptions and limitations

The token estimate is approximate; measured throughput from a previous model/runtime period may not predict the current device state. Output throughput is used as a proxy for prompt plus output execution. The urgency function is heuristic. Pressure thresholds use whole-host and whole-device telemetry and do not identify per-request resource usage. The starvation override bounds scheduler postponement only while the process and admission gate continue to make progress; it cannot guarantee completion during persistent overload, backend failure, or sustained resource pressure.
