import pytest
import asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient
from types import SimpleNamespace

from app.core.model_router import ModelRouter
from app.routing.model_registry import ModelRegistry, normalize_models
from app.routing.quality import evaluate, rouge_l, token_f1
from app.schemas import InferenceRequest, QueuedRequest
from app.storage.database import Database
from app.inference.base import GenerationResult


def test_discovery_empty_and_missing_name():
    assert normalize_models({"models":[{}, {"name":"llama3.2:1b"}]})[0]["identifier"]=="llama3.2:1b"
    assert normalize_models({"models":[]})==[]


@pytest.mark.asyncio
async def test_ollama_client_model_discovery(monkeypatch):
    from app.inference.ollama_client import OllamaClient
    class Response:
        def raise_for_status(self): pass
        def json(self): return {"models":[{"name":"llama3.2:1b","size":9}]}
    async def get(*args,**kwargs): return Response()
    monkeypatch.setattr("httpx.AsyncClient.get",get)
    assert await OllamaClient("http://ollama").models()==[{"name":"llama3.2:1b","size":9}]


def test_registry_unavailable_service_marks_cached_models_unavailable():
    registry=ModelRegistry(); registry.refresh({"models":[{"name":"qwen2.5:7b"}]})
    registry.mark_unavailable("offline")
    assert registry.identifiers()==[] and registry.error=="offline"


def test_manual_selection_and_invalid_identifier():
    router=ModelRouter()
    req=QueuedRequest(InferenceRequest(prompt="hello"))
    assert router.select(req,["gemma2:2b"],manual_model="gemma2:2b")[0]=="gemma2:2b"
    with pytest.raises(ValueError,match="not currently available"):
        router.select(req,["gemma2:2b"],manual_model="unknown:1b")


def test_automatic_selection_uses_observed_history_and_single_fallback():
    router=ModelRouter(default_model="qwen2.5:1.5b",weights={"quality":0.5,"latency":0.4,"resource":0.1})
    router.profiles={"qwen2.5:7b":{"average_latency_ms":1200,"quality_scores":{"general":{"score":0.95}}},
                     "gemma2:2b":{"average_latency_ms":300,"quality_scores":{"general":{"score":0.7}}}}
    req=QueuedRequest(InferenceRequest(prompt="answer",required_quality=0.6,latency_target_ms=1000))
    model,reason=router.select(req,list(router.profiles))
    assert model=="gemma2:2b" and "QARA selected" in reason and "measured" in reason
    only,reason=router.select(req,["llama3.2:1b"])
    assert only=="llama3.2:1b" and "single-model fallback" in reason


def test_no_models_and_resource_pressure_filter():
    req=QueuedRequest(InferenceRequest(prompt="answer"))
    with pytest.raises(RuntimeError,match="No Ollama models"):
        ModelRouter().select(req,[])
    router=ModelRouter()
    router.profiles={"large":{"resource_observations":{"peak_gpu_memory_gb":9}},"small":{"resource_observations":{"peak_gpu_memory_gb":2}}}
    assert router.select(req,["large","small"],resource_pressure={"gpu_memory_total_gb":8,"gpu_memory_used_gb":1})[0]=="small"


def test_routing_decision_persistence(tmp_path):
    db=Database(str(tmp_path/"models.sqlite")); db.initialize()
    db.save_routing("request-1","gemma2:2b","QARA selected due to measured latency")
    assert db.rows("routing_decisions")[0]["reason"].startswith("QARA selected")


def test_quality_metrics():
    assert evaluate("exact_match"," BLUE ","BLUE")==("exact_match",1.0)
    assert token_f1("Paris, France","Paris")>0.5
    assert rouge_l("Cats are companions","Cats are companions") == 1.0
    assert evaluate("code","def add(a,b): return a+b","def add(a,b): return a+b")==("code_correctness",1.0)
    assert evaluate("code","not valid python !","ref")==("code_correctness",0.0)


def test_sequential_benchmark_records_measurements_and_quality(tmp_path,monkeypatch):
    from app.api.routes import router
    from app.monitoring.system_monitor import sample_system
    monkeypatch.setattr("app.monitoring.system_monitor.sample_system",lambda:{"cpu_percent":12,"ram_used_gb":3,"ram_percent":40,"gpu_utilization":None,"gpu_memory_used_gb":None,"gpu_memory_total_gb":None})
    db=Database(str(tmp_path/"bench.sqlite")); db.initialize()
    class Backend:
        async def models(self): return [{"name":"tiny:1b"}]
        async def generate(self,prompt,model,max_tokens,temperature,**kwargs):
            answer="BLUE" if "BLUE" in prompt else "def add(a,b): return a+b" if "function named add" in prompt else "Cats are domesticated mammals kept as companions." if "Summarize" in prompt else "Paris"
            return GenerationResult(answer,model,4,5,1,10,12,None)
    api=FastAPI(); api.include_router(router)
    api.state.backend=Backend(); api.state.registry=ModelRegistry(db); api.state.database=db; api.state.benchmark_lock=asyncio.Lock()
    api.state.settings=SimpleNamespace(model_keep_alive="5m",model_context_length=4096)
    with TestClient(api) as client: result=client.post("/api/v1/models/benchmark?seed=7")
    assert result.status_code==200
    assert result.json()["execution"]=="sequential" and len(result.json()["runs"])==4
    assert len(db.rows("model_benchmark_runs"))==4
    assert len(db.rows("model_quality_evaluations"))==4
