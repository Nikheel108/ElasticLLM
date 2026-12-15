"""Best-effort CPU/RAM and NVIDIA telemetry without fabricated fallbacks."""
from __future__ import annotations
import shutil, subprocess
try:
    import psutil
except ImportError:
    psutil = None

def sample_system() -> dict:
    data = {"timestamp": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
            "cpu_percent": psutil.cpu_percent(interval=None) if psutil else None,
            "ram_percent": psutil.virtual_memory().percent if psutil else None,
            "ram_used_gb": round(psutil.virtual_memory().used/1024**3, 3) if psutil else None,
            "gpu_available": False, "gpu_name": None, "gpu_utilization": None, "gpu_memory_used_gb": None,
            "gpu_memory_total_gb": None, "gpu_memory_available_gb": None}
    nvsmi = shutil.which("nvidia-smi")
    if nvsmi:
        try:
            result = subprocess.run([nvsmi, "--query-gpu=name,utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=2, check=True)
            parts=[part.strip() for part in result.stdout.splitlines()[0].split(",")]
            name=",".join(parts[:-3]); util,used,total=(float(part) for part in parts[-3:])
            data.update(gpu_available=True,gpu_name=name,gpu_utilization=util,gpu_memory_used_gb=round(used/1024,3),gpu_memory_total_gb=round(total/1024,3),gpu_memory_available_gb=round((total-used)/1024,3))
        except (OSError, subprocess.SubprocessError, ValueError, IndexError): pass
    return data
