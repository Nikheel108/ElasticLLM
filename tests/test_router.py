from app.core.model_router import ModelRouter
from app.schemas import InferenceRequest, QueuedRequest
from app.routing.model_registry import normalize_models
def test_single_model_mode_is_explicit():
    model,reason=ModelRouter().select(QueuedRequest(InferenceRequest(prompt="hello")))
    assert model=="qwen2.5:1.5b" and "single-model" in reason

def test_discovery_uses_only_models_in_ollama_payload():
    records=normalize_models({"models":[{"name":"gemma2:2b","size":123,"modified_at":"today","details":{"family":"gemma","parameter_size":"2B","quantization_level":"Q4_K_M"}}]})
    assert len(records)==1 and records[0]["identifier"]=="gemma2:2b"
    assert records[0]["size_bytes"]==123 and records[0]["quantization"]=="Q4_K_M"
