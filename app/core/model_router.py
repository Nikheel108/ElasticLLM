"""Transparent Quality-Aware Resource-Adaptive model selection."""
from __future__ import annotations


class ModelRouter:
    def __init__(self, profiles=None, weights=None, default_model="qwen2.5:1.5b"):
        self.profiles = profiles or {default_model: {"context_limit": 32768}}
        self.weights = weights or {"quality": 0.55, "latency": 0.30, "resource": 0.15}
        self.default_model = default_model
        self.history: list[dict] = []

    def select(self, request, available: list[str] | None = None, *, manual_model=None, resource_pressure=None):
        choices = list(dict.fromkeys(available if available is not None else self.profiles.keys()))
        if manual_model:
            if manual_model not in choices:
                raise ValueError(f"Requested model '{manual_model}' is not currently available in Ollama")
            decision = (manual_model, "manual model selection")
            self.history.append({"model":decision[0],"reason":decision[1],"automatic":False})
            return decision
        if not choices:
            raise RuntimeError("No Ollama models are available; start Ollama and install a model locally")
        if len(choices) == 1:
            decision = (choices[0], "single-model fallback; only installed model is available")
            self.history.append({"model":decision[0],"reason":decision[1],"automatic":True})
            return decision

        candidates=[]
        for name in choices:
            profile=self.profiles.get(name,{})
            context=profile.get("context_length") or profile.get("context_limit")
            if context and request.input_tokens + request.max_output_tokens > context:
                continue
            quality_map=profile.get("quality_scores",{})
            task_quality=quality_map.get(request.task_type,{}) if isinstance(quality_map,dict) else {}
            quality=task_quality.get("score") if isinstance(task_quality,dict) else None
            if quality is None and isinstance(task_quality,dict):
                values=[value for value in task_quality.values() if isinstance(value,(int,float))]
                quality=sum(values)/len(values) if values else task_quality.get("quality")
            if quality is None and request.required_quality > 0.5:
                continue
            if quality is not None and quality < request.required_quality:
                continue
            observations=profile.get("resource_observations",{})
            required_memory=observations.get("peak_gpu_memory_gb") if isinstance(observations,dict) else None
            if required_memory is not None and resource_pressure and resource_pressure.get("gpu_memory_total_gb") is not None:
                available_memory=float(resource_pressure["gpu_memory_total_gb"])-float(resource_pressure.get("gpu_memory_used_gb") or 0)
                if float(required_memory)>available_memory:
                    continue
            tps=profile.get("output_tokens_per_second")
            mean_latency=profile.get("average_latency_ms")
            mean_output=profile.get("average_output_tokens")
            if tps:
                overhead=max(0.0,(mean_latency or 0)-((mean_output or 0)/tps*1000))
                latency=overhead + request.estimated_output_tokens / tps * 1000
            else:
                latency=mean_latency if mean_latency is not None else float(request.estimated_output_tokens)*100
            if request.latency_target_ms is not None and latency > request.latency_target_ms:
                continue
            candidates.append((name,profile,quality,latency))
        if not candidates:
            raise ValueError("No available model meets the request context, measured quality, and latency requirements")
        max_latency=max(row[3] for row in candidates) or 1
        pressure=resource_pressure or {}
        ram=float(pressure.get("ram_percent") or 0)
        gpu_used=pressure.get("gpu_memory_used_gb")
        gpu_total=pressure.get("gpu_memory_total_gb")
        gpu_ratio=(float(gpu_used)/float(gpu_total)*100) if gpu_used is not None and gpu_total else 0
        pressure_pct=max(ram,gpu_ratio)
        scored=[]
        for name,profile,quality,latency in candidates:
            # Unknown quality is explicitly neutral and does not imply superiority.
            quality_score=float(quality) if quality is not None else 0.5
            latency_score=1-latency/max_latency
            observations=profile.get("resource_observations",{})
            memory=(observations.get("system_gpu_memory_used_peak_gb") or observations.get("peak_gpu_memory_gb")) if isinstance(observations,dict) else None
            total=pressure.get("gpu_memory_total_gb")
            available_memory=(float(total)-float(gpu_used or 0)) if total is not None else None
            resource_score=(max(0,1-float(memory)/available_memory) if memory is not None and available_memory and available_memory>0 else 0.5)
            score=(self.weights.get("quality",0)*quality_score + self.weights.get("latency",0)*latency_score + self.weights.get("resource",0)*resource_score)
            scored.append((score,name,quality,latency,quality_score,latency_score,resource_score))
        score,name,quality,latency,qs,ls,rs=max(scored,key=lambda item:(item[0],item[1]==self.default_model))
        reason=(f"QARA selected {name}: score={score:.3f} (quality={qs:.3f}" +
                (" measured" if quality is not None else " unmeasured/neutral") +
                f", latency={latency:.0f}ms estimate, resource_fit={rs:.3f}, system_pressure(cpu={pressure.get('cpu_percent')},ram={pressure.get('ram_percent')},gpu={pressure.get('gpu_utilization')},gpu_memory={gpu_used}/{gpu_total}GB); weights={self.weights}")
        self.history.append({"model":name,"reason":reason,"automatic":True,"score":score})
        return name,reason
