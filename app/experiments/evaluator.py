"""Compute trial metrics from observed outcomes and telemetry only."""
from __future__ import annotations

import math
import statistics
from datetime import datetime


def jain_fairness(values):
    values=[max(0,float(v)) for v in values]
    return sum(values)**2/(len(values)*sum(v*v for v in values)) if values and any(values) else None


def _mean(values):
    present=[float(value) for value in values if value is not None and math.isfinite(float(value))]
    return statistics.mean(present) if present else None


def summarize_repetitions(summaries, metrics):
    """Return mean and sample SD for measured per-repetition metrics."""
    output={}
    for metric in metrics:
        values=[float(summary[metric]) for summary in summaries
                if summary.get(metric) is not None and math.isfinite(float(summary[metric]))]
        output[metric]={"mean":statistics.mean(values) if values else None,
                        "stdev":statistics.stdev(values) if len(values)>1 else None,
                        "observed_repetitions":len(values)}
    return output


def summarize(rows, telemetry=None, starvation_threshold_ms=300_000):
    """Summarize actual run rows. Empty measurements remain ``None``.

    Fairness is Jain's index over successful per-request service efficiency,
    ``1 / (1 + queue_wait_seconds)``. Starvation is a dispatched request whose
    queue wait reaches the configured threshold.
    """
    rows=list(rows); telemetry=list(telemetry or [])
    good=[r for r in rows if r.get("success")]
    lat=[float(r["end_to_end_ms"]) for r in good if r.get("end_to_end_ms") is not None]
    waits=[float(r["queue_wait_ms"]) for r in rows if r.get("queue_wait_ms") is not None]
    rates=[float(r["tokens_per_second"]) for r in good if r.get("tokens_per_second") is not None]
    percentile=lambda p: sorted(lat)[min(len(lat)-1,math.ceil(p*len(lat))-1)] if lat else None
    dispatch_times=[]; completion_times=[]
    for row in good:
        try:
            dispatch_times.append(datetime.fromisoformat(row["dispatch_at"]).timestamp())
            completion_times.append(datetime.fromisoformat(row["completion_at"]).timestamp())
        except (KeyError, TypeError, ValueError):
            continue
    measured_span=(max(completion_times)-min(dispatch_times)) if completion_times and dispatch_times else 0
    throughput=len(good)/measured_span if measured_span>0 else None
    deadlines=[r for r in good if r.get("deadline_ms") is not None]
    fairness_values=[1/(1+max(0,float(r["queue_wait_ms"]))/1000) for r in good if r.get("queue_wait_ms") is not None]
    fairness=jain_fairness(fairness_values)
    result={
        "submitted":len(rows), "completed":len(good), "failed":len(rows)-len(good),
        "throughput_rps":throughput,
        "mean_latency_ms":statistics.mean(lat) if lat else None,
        "median_latency_ms":statistics.median(lat) if lat else None,
        "p95_latency_ms":percentile(.95), "p99_latency_ms":percentile(.99),
        "mean_queue_wait_ms":statistics.mean(waits) if waits else None,
        "mean_output_tokens_per_second":statistics.mean(rates) if rates else None,
        "deadline_success_rate":sum(bool(r.get("deadline_met")) for r in deadlines)/len(deadlines) if deadlines else None,
        "starvation_incidents":sum(float(r["queue_wait_ms"]) >= starvation_threshold_ms for r in rows if r.get("queue_wait_ms") is not None),
        "jain_service_efficiency_fairness":fairness,
        "jain_fairness_queue_wait":fairness,
        "cpu_mean_percent":_mean(r.get("cpu_percent") for r in telemetry),
        "ram_mean_percent":_mean(r.get("ram_percent") for r in telemetry),
        "gpu_mean_percent":_mean(r.get("gpu_utilization") for r in telemetry),
        "gpu_memory_mean_used_gb":_mean(r.get("gpu_memory_used_gb") for r in telemetry),
        "gpu_memory_mean_total_gb":_mean(r.get("gpu_memory_total_gb") for r in telemetry),
    }
    result["mean_response_time_ms"]=result["mean_latency_ms"]
    return result
