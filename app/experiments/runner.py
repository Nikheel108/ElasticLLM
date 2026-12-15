"""Compare policies on the same seeded, time-indexed workload trace."""
from __future__ import annotations

import asyncio
import csv
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.core.queue_manager import QueueFullError
from app.experiments.evaluator import summarize, summarize_repetitions
from app.experiments.workload_generator import SCENARIOS, WorkloadGenerator
from app.experiments.routing_results import model_switch_count
from app.schemas import InferenceRequest

POLICIES = ("fifo", "sjf", "priority", "raads")
VARIABILITY_METRICS = ("mean_latency_ms", "median_latency_ms", "p95_latency_ms", "p99_latency_ms",
                       "mean_queue_wait_ms", "throughput_rps", "deadline_success_rate", "starvation_incidents",
                       "jain_service_efficiency_fairness", "cpu_mean_percent", "ram_mean_percent", "gpu_mean_percent",
                       "gpu_memory_mean_used_gb")


async def run_experiment(workers, queue, count=100, arrival_rate=1, policies=None, repetitions=1,
                         output_dir="results", comparison_id=None, scenario="mixed", seed=42):
    policies=tuple(policies or POLICIES)
    if set(policies) != set(POLICIES):
        raise ValueError(f"A comparison must include all policies: {', '.join(POLICIES)}")
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario: {scenario}")
    if count < 1 or arrival_rate <= 0 or repetitions < 1:
        raise ValueError("count, arrival_rate and repetitions must be positive")
    comparison_id=comparison_id or str(uuid.uuid4())
    trace=list(WorkloadGenerator(seed).generate_scenario(scenario,count,arrival_rate))
    baseline_throughput=workers.scheduler.throughput_tps
    output=Path(output_dir); output.mkdir(parents=True,exist_ok=True); results=[]; raw=[]
    for repetition in range(1,repetitions+1):
        for policy in policies:
            workers.scheduler.policy=policy
            workers.scheduler.throughput_tps=baseline_throughput
            workers.scheduler.throughput_observations=0
            started=datetime.now(timezone.utc)
            accepted_ids=set(); rejected=0; previous_offset=0
            for row in trace:
                delay=max(0,(row["arrival_offset_ms"]-previous_offset)/1000)
                previous_offset=row["arrival_offset_ms"]
                if delay: await asyncio.sleep(delay)
                data=InferenceRequest(prompt=row["prompt"],task_type=row["task_type"],priority=row["priority"],
                    max_output_tokens=row["max_output_tokens"],estimated_output_tokens=row["estimated_output_tokens"],
                    deadline_ms=row["deadline_ms"])
                try:
                    request=await queue.submit(data)
                    accepted_ids.add(request.request_id)
                except QueueFullError:
                    rejected += 1
            while accepted_ids:
                observed=await workers.metrics.snapshot()
                observed_ids={item.get("request_id") for item in observed}
                if accepted_ids.issubset(observed_ids):
                    break
                await asyncio.sleep(.2)
            ended=datetime.now(timezone.utc)
            all_rows=await workers.metrics.snapshot()
            observed=[row for row in all_rows if row.get("request_id") in accepted_ids]
            telemetry=await asyncio.to_thread(workers.database.rows,"system_telemetry",5000)
            telemetry=[row for row in telemetry if row.get("timestamp") and started.isoformat() <= row["timestamp"] <= ended.isoformat()]
            summary=summarize(observed,telemetry,workers.scheduler.starvation_seconds*1000)
            summary.update(offered=count,accepted=len(accepted_ids),rejected_queue_full=rejected)
            result={"experiment_id":str(uuid.uuid4()),"comparison_id":comparison_id,"policy":policy,
                    "repetition":repetition,"scenario":scenario,"seed":seed,"summary":summary}
            results.append(result)
            raw.extend({**row,"experiment_id":result["experiment_id"],"comparison_id":comparison_id,
                        "policy":policy,"repetition":repetition,"scenario":scenario,"seed":seed} for row in observed)
    by_policy={}
    for policy in policies:
        trials=[result["summary"] for result in results if result["policy"]==policy]
        by_policy[policy]=summarize_repetitions(trials,VARIABILITY_METRICS)
    for result in results:
        result["aggregate_variability"]=by_policy[result["policy"]]
        config={"comparison_id":comparison_id,"policy":result["policy"],"repetition":result["repetition"],
                "count":count,"arrival_rate":arrival_rate,"scenario":scenario,"seed":seed,
                "scheduler_initial_throughput_tokens_per_second":baseline_throughput,
                "scheduler_fallback_throughput_tokens_per_second":workers.scheduler.fallback_throughput_tps}
        stored_summary={**result["summary"],"aggregate_variability":result["aggregate_variability"]}
        await asyncio.to_thread(workers.database.save_experiment,result["experiment_id"],config,stored_summary)
    with (output/"experiment_summary.csv").open("w",newline="",encoding="utf-8") as stream:
        writer=csv.DictWriter(stream,fieldnames=["experiment_id","comparison_id","policy","repetition","scenario","seed","summary","aggregate_variability"])
        writer.writeheader()
        for result in results:
            writer.writerow({**result,"summary":json.dumps(result["summary"]),"aggregate_variability":json.dumps(result["aggregate_variability"])})
    if raw:
        with (output/"experiment_requests.csv").open("w",newline="",encoding="utf-8") as stream:
            writer=csv.DictWriter(stream,fieldnames=list(dict.fromkeys(key for row in raw for key in row)))
            writer.writeheader(); writer.writerows(raw)
    return results


async def run_model_routing_experiment(workers, queue, experiment_id, count, arrival_rate, scenario, seed, configurations):
    """Compare manual and QARA model modes against one identical seeded trace."""
    import math
    if scenario not in SCENARIOS or count < 1 or arrival_rate <= 0:
        raise ValueError("Invalid model-routing workload parameters")
    trace=list(WorkloadGenerator(seed).generate_scenario(scenario,count,arrival_rate))
    results=[]
    for config in configurations:
        started=datetime.now(timezone.utc); accepted=[]; rejected=0; previous_offset=0
        for sequence,row in enumerate(trace):
            delay=max(0,(row["arrival_offset_ms"]-previous_offset)/1000); previous_offset=row["arrival_offset_ms"]
            if delay: await asyncio.sleep(delay)
            data=InferenceRequest(prompt=row["prompt"],task_type=row["task_type"],priority=row["priority"],
                max_output_tokens=row["max_output_tokens"],estimated_output_tokens=row["estimated_output_tokens"],
                deadline_ms=row["deadline_ms"],model=config.get("model"),auto_route=config["mode"]=="automatic")
            try:
                item=await queue.submit(data); accepted.append(item.request_id)
                await asyncio.to_thread(workers.database.link_model_routing_request,experiment_id,config["name"],sequence,item.request_id)
            except QueueFullError: rejected+=1
        while accepted:
            states=[await asyncio.to_thread(workers.database.get_request,rid) for rid in accepted]
            if all(state and state["status"] in {"COMPLETED","FAILED"} for state in states): break
            await asyncio.sleep(.1)
        ended=datetime.now(timezone.utc)
        rows=await asyncio.to_thread(workers.database.model_routing_requests,experiment_id,config["name"])
        ordered=[row for row in rows if row.get("dispatch_at")]
        latencies=sorted(row["end_to_end_ms"] for row in ordered if row.get("end_to_end_ms") is not None)
        succeeded=sum(bool(row.get("success")) for row in ordered); failed=len(accepted)-succeeded
        selected=[row.get("selected_model") for row in ordered if row.get("selected_model")]
        unique=sorted(set(selected)); switches=model_switch_count(ordered)
        elapsed=max(0,(ended-started).total_seconds())
        summary={"submitted":count,"accepted":len(accepted),"rejected":rejected,"succeeded":succeeded,"failed":failed,
            "distinct_models":len(unique),"model_switches":switches,"average_latency_ms":sum(latencies)/len(latencies) if latencies else None,
            "p95_latency_ms":latencies[max(0,math.ceil(.95*len(latencies))-1)] if latencies else None,
            "duration_seconds":elapsed,"throughput_rps":succeeded/elapsed if elapsed>0 else None}
        record={"experiment_id":experiment_id,"configuration":config["name"],"mode":config["mode"],"model":config.get("model"),
            "started_at":started.isoformat(),"completed_at":ended.isoformat(),"scenario":scenario,"seed":seed,"summary":summary}
        await asyncio.to_thread(workers.database.save_model_routing_experiment,experiment_id,config["name"],config["mode"],config.get("model"),started.isoformat(),ended.isoformat(),
            {"scenario":scenario,"seed":seed,"count":count,"arrival_rate":arrival_rate,"scheduler_policy":workers.scheduler.policy,"worker_count":workers.worker_count,
             "max_concurrency":workers.admission.max_concurrency,"available_models_at_start":workers.registry.identifiers() if workers.registry else [],"configurations":configurations},summary)
        results.append(record)
    return results
