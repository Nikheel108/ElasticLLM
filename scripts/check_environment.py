"""Report available Python, Ollama, and hardware telemetry."""
import json, shutil, subprocess, sys, urllib.request

print(f"Python: {sys.version.split()[0]}")
try:
    with urllib.request.urlopen("http://127.0.0.1:11434/api/tags",timeout=2) as response:
        print(f"Ollama: reachable (HTTP {response.status})")
        print("Models:",", ".join(m["name"] for m in json.load(response).get("models",[])) or "none")
except Exception as exc: print(f"Ollama: unavailable ({exc})")
nvsmi=shutil.which("nvidia-smi")
if nvsmi:
    try:
        result=subprocess.run([nvsmi,"--query-gpu=name,compute_cap,memory.total","--format=csv,noheader"],capture_output=True,text=True,timeout=3,check=True)
        print("NVIDIA GPU:",result.stdout.strip())
    except Exception as exc: print(f"NVIDIA telemetry unavailable: {exc}")
else: print("NVIDIA GPU: nvidia-smi not found")
