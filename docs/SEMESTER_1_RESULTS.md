# Semester 1 Results

## Status

No comparative experiment results are included in this repository yet. The implementation and report format are prepared, but measurements must be generated on the target machine with Ollama and the selected local model. No performance gain is claimed for RAADS.

## Environment record

| Field | Value |
| --- | --- |
| Repository revision | To be recorded |
| Date/time and operator | To be recorded |
| OS and Python version | To be recorded |
| CPU / RAM | To be recorded |
| GPU / VRAM | To be recorded |
| NVIDIA driver and Ollama version | To be recorded |
| Model and quantization | To be recorded |
| Worker / max concurrency | To be recorded |
| RAM / GPU pressure thresholds | To be recorded |
| RAADS weights / fallback throughput | To be recorded |

## Protocol and artifacts

Follow [Semester 1 experiment protocol](SEMESTER_1_EXPERIMENTS.md). Attach the generated `results/experiment_summary.csv`, `results/experiment_requests.csv`, and a copy of the settings used. Report scenario, seed, arrival settings, request count, and repetitions.

## Results table

Fill this table from measured output. Report mean ± sample standard deviation across repetitions; mark unavailable telemetry `N/A`. Do not fill missing observations with estimates.

| Scenario | Policy | Mean response ms | Median ms | P95 ms | P99 ms | Mean queue wait ms | Throughput req/s | Deadline success | Starvation incidents | Jain service-efficiency fairness | CPU % | RAM % | GPU % | GPU memory GB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Not run | FIFO | — | — | — | — | — | — | — | — | — | — | — | N/A | N/A |
| Not run | SJF | — | — | — | — | — | — | — | — | — | — | — | N/A | N/A |
| Not run | Priority | — | — | — | — | — | — | — | — | — | — | — | N/A | N/A |
| Not run | RAADS | — | — | — | — | — | — | — | — | — | — | — | N/A | N/A |

## Interpretation

Complete only after measurement. Discuss variability, failures, deadline-bearing request behavior, starvation observations, resource saturation, and limitations of the throughput estimate. A lower average response time alone is insufficient to conclude that a policy is better for all workloads. State whether the observations support, reject, or leave uncertain each hypothesis.

## Deviations and limitations

Record warm-up policy, unexpected system load, backend errors, missing telemetry, incomplete campaigns, and any changed settings here. The queue and scheduler are in-memory; model/runtime nondeterminism and whole-device GPU readings limit cross-machine comparisons.
