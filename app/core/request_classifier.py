"""Baseline request classification and token estimation."""
def estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)

def classify(prompt: str) -> tuple[str, float]:
    words = prompt.lower().split()
    if any(k in words for k in ("summarize", "summary", "translate")):
        return "summarization", 0.25
    if any(k in words for k in ("code", "debug", "implement", "function")):
        return "coding", 0.75
    if len(words) > 300:
        return "long_context", 0.65
    return "general", min(0.6, len(words) / 500)
