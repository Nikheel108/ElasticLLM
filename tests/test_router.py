from app.core.model_router import ModelRouter
from app.schemas import InferenceRequest, QueuedRequest
def test_single_model_mode_is_explicit():
    model,reason=ModelRouter().select(QueuedRequest(InferenceRequest(prompt="hello")))
    assert model=="qwen2.5:1.5b" and "single-model" in reason
