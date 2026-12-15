# Model benchmarks and quality evaluation

Use the Models page's **Run sequential model benchmark** control or call:

```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/models/benchmark?seed=42"
```

The API refreshes installed models, shuffles one fixed four-prompt suite with the supplied seed, and runs each prompt on each installed model one at a time. Generation uses temperature zero and a common output limit. A lock prevents overlapping model benchmark campaigns. The installed model set and prompt order are included in the response and SQLite rows.

Recorded values include backend total latency, Ollama prompt/output token counts, output tokens per second when Ollama supplies enough timing data, sampled host CPU/RAM and available NVIDIA GPU utilization/memory, and the returned answer. TTFT is null because Ollama is called with `stream: false`. GPU fields remain null where `nvidia-smi` is unavailable. System readings are not per-request GPU attribution.

The small labeled suite includes an exact response, a factual answer scored with token F1, a summary scored with ROUGE-L, and a Python `add(a,b)` implementation checked statically for syntax and the expected addition return expression. The code check never executes generated source. Results go into `model_quality_evaluations`, separate from latency/resource rows. Unlabeled requests do not receive a quality score.

This suite is a smoke comparison, not a broad accuracy evaluation. Results depend on Ollama version, hardware load, quantization, context settings, and other local processes. The repository does not contain collected real-hardware results at implementation time; run the benchmark locally before drawing model-quality or performance conclusions. Benchmarking is sequential to fit the development GPU's memory limit and to avoid intentional simultaneous model loading.
