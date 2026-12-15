# Semester 1 Experiment Protocol

## Aim

Compare FIFO, SJF, Priority, and RAADS on the same generated request traces using the configured local Ollama model. This protocol defines the measurements; it makes no claim that RAADS is faster or fairer until recorded trials support that conclusion.

## Workload scenarios

The seeded workload generator provides short requests, long requests, mixed lengths, varied priorities, deadline-bearing requests, sudden bursts, sustained overload, and post-overload recovery. Use a fixed seed and save the generated trace with each report. Within a comparison repetition, all four policies consume the same prompts, priorities, output limits, deadlines, and arrival offsets.

## Independent and controlled variables

- **Independent variable:** scheduling policy (`fifo`, `sjf`, `priority`, `raads`).
- **Controlled inputs:** prompt trace, random seed, request count, arrival offsets, local model, and generation parameters.
- **System context to record:** CPU/RAM/GPU, Ollama/model version, worker and concurrency settings, pressure limits, scheduler weights, and fallback or historical throughput estimate.
- **Repetitions:** run multiple repetitions and report per-policy mean and standard deviation; do not collapse raw trial results.

## Metrics and definitions

- **Response time:** completion minus submission, in milliseconds; report mean, median, p95, and p99 for successful requests.
- **Queue waiting time:** dispatch minus submission; report mean over requests with a measured dispatch.
- **Throughput:** successful completions divided by the measured span from first dispatch to last completion, in requests/second.
- **Deadline success rate:** successful requests meeting their relative deadline divided by successful requests with a deadline. Requests without deadlines are excluded.
- **Starvation incidents:** dispatched requests whose queue waiting time is at least the configured starvation threshold (default 300 seconds).
- **Jain fairness:** calculate over per-request service efficiency `1 / (1 + queue_wait_seconds)` for successful dispatches. `J = (sum(x))^2 / (n * sum(x^2))`. This definition measures equality of service efficiency, not user-level allocation fairness; 1 is equal efficiency and values approaching 0 indicate a less even distribution.
- **CPU/RAM/GPU utilization and GPU memory:** arithmetic mean of recorded host telemetry samples during the trial window. Missing GPU readings remain null and are reported as unavailable.
- **Variability:** across repetitions, report the arithmetic mean and sample standard deviation for each metric where enough observations exist. A single repetition has no standard deviation.

Failed requests count toward failure totals but are excluded from successful latency/throughput denominators. Metric handling for empty populations is `null`, not zero. No metric is estimated or invented to fill missing observations.

## Procedure

1. Record the repository revision, config, model identity, Ollama version, hardware, and seed.
2. Confirm Ollama and the selected model are reachable. Warm-up requests, if used, must be excluded consistently and documented.
3. Select one scenario, request count, arrival rate, seed, and repetition count.
4. Start one comparison campaign. The runner uses one common trace for each policy and repetition and stores raw requests, per-trial summaries, aggregate variability, and sampled utilization.
5. Repeat with other scenarios. Keep settings stable within a comparison; change only the intended workload dimension.
6. Report all trials, failures, missing telemetry, and deviations. Do not infer performance improvement from a single run.

## Running

With the backend running, use:

```powershell
.\.venv\Scripts\python.exe scripts\run_experiment.py --count 100 --arrival-rate 1 --repetitions 3 --scenario mixed --seed 42
```

Available scenario names are listed by `scripts\run_experiment.py --help`. The API equivalent is `POST /api/v1/experiments/run` with `count`, `arrival_rate`, `repetitions`, `scenario`, and `seed` query parameters. The dashboard's Experiments view launches a live comparison.

## Output

The runner writes `results/experiment_summary.csv` (one row per policy and repetition with aggregate variability attached) and `results/experiment_requests.csv` (request-level observations). SQLite stores the experiment configuration and per-run summary. Preserve the CSV and config snapshot with the final report. These are actual local-inference observations; model execution and GPU telemetry may vary across runs.
