from app.experiments.evaluator import summarize, summarize_repetitions, jain_fairness
def test_summary_uses_observed_rows():
    summary=summarize([{"success":True,"end_to_end_ms":10,"queue_wait_ms":2,"tokens_per_second":5,"deadline_met":1,
      "dispatch_at":"2026-01-01T00:00:00+00:00","completion_at":"2026-01-01T00:00:01+00:00"},{"success":False}])
    assert summary["completed"]==1 and summary["failed"]==1 and summary["mean_latency_ms"]==10
    assert summary["throughput_rps"]==1
def test_jain_index_bounds():
    assert jain_fairness([1,1])==1 and jain_fairness([1,0])==.5

def test_percentiles_deadline_population_starvation_and_telemetry():
    rows=[
      {"success":True,"end_to_end_ms":10,"queue_wait_ms":1,"tokens_per_second":4,"deadline_met":1,"deadline_ms":1000,
       "dispatch_at":"2026-01-01T00:00:00+00:00","completion_at":"2026-01-01T00:00:01+00:00"},
      {"success":True,"end_to_end_ms":30,"queue_wait_ms":400,"tokens_per_second":2,"deadline_met":0,"deadline_ms":500,
       "dispatch_at":"2026-01-01T00:00:01+00:00","completion_at":"2026-01-01T00:00:02+00:00"},
      {"success":True,"end_to_end_ms":20,"queue_wait_ms":10,"deadline_met":1,"deadline_ms":None},
    ]
    result=summarize(rows,[{"cpu_percent":10,"ram_percent":40,"gpu_utilization":None,"gpu_memory_used_gb":None}],starvation_threshold_ms=300)
    assert result["median_latency_ms"]==20
    assert result["p95_latency_ms"]==30 and result["p99_latency_ms"]==30
    assert result["deadline_success_rate"]==.5
    assert result["starvation_incidents"]==1
    assert result["cpu_mean_percent"]==10 and result["gpu_mean_percent"] is None

def test_metrics_keep_missing_observations_null():
    result=summarize([])
    assert result["throughput_rps"] is None
    assert result["deadline_success_rate"] is None
    assert result["gpu_memory_mean_used_gb"] is None

def test_repetition_variability_uses_sample_standard_deviation():
    result=summarize_repetitions([{"latency":10},{"latency":20},{"latency":30}], ["latency"])
    assert result["latency"]["mean"]==20
    assert result["latency"]["stdev"]==10
    assert result["latency"]["observed_repetitions"]==3
    assert summarize_repetitions([{"latency":10}], ["latency"])["latency"]["stdev"] is None
