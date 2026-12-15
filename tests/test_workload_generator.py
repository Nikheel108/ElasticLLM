import pytest
from app.experiments.workload_generator import SCENARIOS, WorkloadGenerator


def test_scenario_replay_is_deterministic():
    left=list(WorkloadGenerator(17).generate_scenario("mixed",count=20,arrival_rate=3))
    right=list(WorkloadGenerator(17).generate_scenario("mixed",count=20,arrival_rate=3))
    assert left==right
    assert len(left)==20


def test_every_named_scenario_produces_equivalent_trace():
    assert set(SCENARIOS)=={"short","long","mixed","priorities","deadlines","burst","overload","recovery"}
    for scenario in SCENARIOS:
        trace=list(WorkloadGenerator(42).generate_scenario(scenario,count=12,arrival_rate=2))
        assert [row["request_id"] for row in trace]==[f"synthetic-{i:05d}" for i in range(12)]
        assert all(trace[i]["arrival_offset_ms"] < trace[i+1]["arrival_offset_ms"] for i in range(11))


def test_short_long_deadline_burst_overload_and_recovery_scenarios():
    short=list(WorkloadGenerator(1).generate_scenario("short",count=3))
    long=list(WorkloadGenerator(1).generate_scenario("long",count=3))
    deadlines=list(WorkloadGenerator(1).generate_scenario("deadlines",count=3))
    burst=list(WorkloadGenerator(1).generate_scenario("burst",count=12))
    overload=list(WorkloadGenerator(1).generate_scenario("overload",count=12))
    recovery=list(WorkloadGenerator(1).generate_scenario("recovery",count=12))
    assert set(row["max_output_tokens"] for row in short)=={32}
    assert set(row["max_output_tokens"] for row in long)=={512}
    assert all(row["deadline_ms"] is not None for row in deadlines)
    assert burst[1]["arrival_offset_ms"]-burst[0]["arrival_offset_ms"] < burst[10]["arrival_offset_ms"]-burst[9]["arrival_offset_ms"]
    assert overload[1]["arrival_offset_ms"]-overload[0]["arrival_offset_ms"] == 50
    assert recovery[5]["arrival_offset_ms"]-recovery[4]["arrival_offset_ms"] < recovery[6]["arrival_offset_ms"]-recovery[5]["arrival_offset_ms"]


def test_unknown_scenario_rejected():
    with pytest.raises(ValueError):
        list(WorkloadGenerator().generate_scenario("not-real",count=1))
