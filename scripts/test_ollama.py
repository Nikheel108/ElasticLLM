"""Check Ollama reachability and configured model availability."""
import asyncio
from app.config import settings
from app.inference.ollama_client import OllamaClient

async def main():
    client=OllamaClient(settings.ollama_url,settings.request_timeout)
    print("Reachable:",await client.is_available())
    try:
        models=await client.models(); print("Models:",", ".join(models) or "none")
        if settings.default_model not in models: raise SystemExit(f"Configured model {settings.default_model} not found; install it manually in Ollama.")
    except Exception as exc: raise SystemExit(str(exc))
if __name__=="__main__": asyncio.run(main())
