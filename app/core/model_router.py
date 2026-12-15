"""Rule-based model selection; one-model mode is explicitly reported."""
class ModelRouter:
    def __init__(self, profiles=None):
        self.profiles = profiles or {"qwen2.5:1.5b": {"context_limit": 32768, "quality": .55}}
    def select(self, request, available: list[str] | None = None) -> tuple[str, str]:
        choices = [name for name in self.profiles if available is None or name in available]
        if not choices: raise RuntimeError("No configured Ollama model is available")
        if len(choices) == 1: return choices[0], "single-model mode; no model comparison performed"
        viable = [name for name in choices if request.input_tokens + request.max_output_tokens <= self.profiles[name].get("context_limit", 4096)]
        if not viable: raise ValueError("Request exceeds every configured model context limit")
        return min(viable, key=lambda name: (self.profiles[name].get("quality", .5) < request.required_quality, self.profiles[name].get("latency_cost", 1))), "rule-based context, quality and latency profile"
