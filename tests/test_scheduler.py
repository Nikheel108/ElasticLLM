from datetime import datetime, timezone, timedelta
import pytest
from app.schemas import InferenceRequest, QueuedRequest
from app.core.scheduler import Scheduler

def req(prompt, priority=0, output=10): return QueuedRequest(InferenceRequest(prompt=prompt,priority=priority,estimated_output_tokens=output))
def test_fifo_order():
    a,b=req("first"),req("second")
    b.submitted_at=a.submitted_at+timedelta(seconds=1)
    assert Scheduler("fifo").choose([b,a]) is a
def test_sjf_order():
    large=req("x "*40,output=100); small=req("x",output=1)
    assert Scheduler("sjf").choose([large,small]) is small
def test_priority_order():
    low,high=req("x",priority=0),req("y",priority=5)
    assert Scheduler("priority").choose([low,high]) is high
def test_aging_prevents_starvation():
    waiting=req("old",priority=0); urgent=req("new",priority=5)
    waiting.submitted_at=datetime.now(timezone.utc)-timedelta(seconds=300)
    assert Scheduler("priority",aging_seconds=30).choose([urgent,waiting]) is waiting

def test_raads_prefers_shorter_runtime_for_equal_age_and_deadline():
    now=datetime.now(timezone.utc)
    short,long=req("small",output=2),req("x "*100,output=200)
    short.submitted_at=long.submitted_at=now-timedelta(seconds=1)
    scheduler=Scheduler("raads",historical_throughput_tps=20)
    assert scheduler.choose([long,short],now) is short

def test_deadline_urgency_increases_and_missing_deadline_is_zero():
    now=datetime.now(timezone.utc)
    soon=req("same",output=10); none=req("same",output=10)
    soon.submitted_at=none.submitted_at=now-timedelta(milliseconds=500)
    soon.deadline_ms=600
    scheduler=Scheduler("raads",historical_throughput_tps=20)
    soon_info=scheduler.explain(soon,now); none_info=scheduler.explain(none,now)
    assert soon_info["deadline_urgency_normalized"] > 0
    assert none_info["deadline_urgency_normalized"] == 0
    assert scheduler.choose([none,soon],now) is soon

def test_raads_starvation_guard_overrides_high_priority_new_work():
    now=datetime.now(timezone.utc)
    old,new=req("old",priority=0),req("new",priority=10)
    old.submitted_at=now-timedelta(seconds=301); new.submitted_at=now
    scheduler=Scheduler("raads",starvation_seconds=300)
    assert scheduler.explain(old,now)["starvation_override"]
    assert scheduler.choose([new,old],now) is old

def test_raads_fallback_and_historical_execution_estimates():
    item=req("hello",output=10)
    fallback=Scheduler("raads",fallback_throughput_tps=10)
    historical=Scheduler("raads",historical_throughput_tps=20)
    assert fallback.explain(item)["estimate_source"] == "fallback throughput"
    assert fallback.estimate_execution_seconds(item) == pytest.approx(historical.estimate_execution_seconds(item)*2)
    historical.record_observation(40)
    assert historical.throughput_tps == 24

def test_equal_scores_use_submission_then_request_id_tiebreak():
    now=datetime.now(timezone.utc)
    a,b=req("same",output=10),req("same",output=10)
    a.submitted_at=b.submitted_at=now
    a.request_id="b"; b.request_id="a"
    assert Scheduler("raads").choose([a,b],now) is b

def test_adaptive_name_remains_compatible_with_raads():
    assert Scheduler("adaptive").policy == "raads"
