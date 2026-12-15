"""SQLite persistence with isolated synchronous operations."""
from __future__ import annotations
import sqlite3
from pathlib import Path

class Database:
    def __init__(self, path: str): self.path=path
    def initialize(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS requests(request_id TEXT PRIMARY KEY, submitted_at TEXT, status TEXT, prompt TEXT, task_type TEXT, model TEXT, result TEXT, error TEXT, routing_reason TEXT);
            CREATE TABLE IF NOT EXISTS inference_runs(run_id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT, scheduling_policy TEXT, dispatch_at TEXT, completion_at TEXT, queue_wait_ms REAL, end_to_end_ms REAL, ttft_ms REAL, prompt_tokens INTEGER, output_tokens INTEGER, tokens_per_second REAL, success INTEGER, deadline_met INTEGER, FOREIGN KEY(request_id) REFERENCES requests(request_id));
            CREATE TABLE IF NOT EXISTS routing_decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT, model TEXT, reason TEXT, created_at TEXT);
            CREATE TABLE IF NOT EXISTS admission_decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT, admitted INTEGER, reason TEXT, created_at TEXT);
            CREATE TABLE IF NOT EXISTS system_telemetry(id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, cpu_percent REAL, ram_percent REAL, ram_used_gb REAL, gpu_utilization REAL, gpu_memory_used_gb REAL, gpu_memory_total_gb REAL, active_requests INTEGER, waiting_requests INTEGER, active_workers INTEGER);
            CREATE TABLE IF NOT EXISTS experiment_runs(experiment_id TEXT PRIMARY KEY, started_at TEXT, config TEXT, summary TEXT);
            CREATE TABLE IF NOT EXISTS model_quality_evaluations(id INTEGER PRIMARY KEY AUTOINCREMENT, model TEXT, task_type TEXT, metric TEXT, score REAL, prompt_id TEXT, created_at TEXT);
            CREATE TABLE IF NOT EXISTS model_benchmark_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, benchmark_id TEXT, seed INTEGER, model TEXT, task_type TEXT, prompt_id TEXT, backend TEXT, total_latency_ms REAL, ttft_ms REAL, input_tokens INTEGER, output_tokens INTEGER, output_tokens_per_second REAL, cpu_percent REAL, ram_used_gb REAL, ram_percent REAL, gpu_utilization REAL, gpu_memory_used_gb REAL, gpu_memory_total_gb REAL, answer TEXT, created_at TEXT);
            CREATE TABLE IF NOT EXISTS model_routing_experiments(experiment_id TEXT, configuration TEXT, mode TEXT, model TEXT, started_at TEXT, completed_at TEXT, config TEXT, summary TEXT, PRIMARY KEY(experiment_id,configuration));
            CREATE TABLE IF NOT EXISTS model_routing_experiment_requests(experiment_id TEXT, configuration TEXT, sequence INTEGER, request_id TEXT, PRIMARY KEY(experiment_id,configuration,request_id));
            """)
            columns={row[1] for row in db.execute("PRAGMA table_info(inference_runs)")}
            if "model" not in columns: db.execute("ALTER TABLE inference_runs ADD COLUMN model TEXT")
            if "backend_duration_ms" not in columns: db.execute("ALTER TABLE inference_runs ADD COLUMN backend_duration_ms REAL")
            request_columns={row[1] for row in db.execute("PRAGMA table_info(requests)")}
            if "routing_reason" not in request_columns: db.execute("ALTER TABLE requests ADD COLUMN routing_reason TEXT")
    def save_request(self, req):
        import json
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT OR REPLACE INTO requests(request_id,submitted_at,status,prompt,task_type,model,result,error,routing_reason) VALUES(?,?,?,?,?,?,?,?,?)", (req.request_id,req.submitted_at.isoformat(),req.status.value,req.prompt,req.task_type,req.selected_model,json.dumps(req.result),req.error,getattr(req,"routing_reason",None)))
    def save_run(self, row):
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO inference_runs(request_id,scheduling_policy,dispatch_at,completion_at,queue_wait_ms,end_to_end_ms,ttft_ms,prompt_tokens,output_tokens,tokens_per_second,success,deadline_met,model,backend_duration_ms) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", tuple(row.get(k) for k in ("request_id","scheduling_policy","dispatch_at","completion_at","queue_wait_ms","end_to_end_ms","ttft_ms","prompt_tokens","output_tokens","tokens_per_second","success","deadline_met","model","backend_duration_ms")))
    def save_routing(self, request_id, model, reason):
        from datetime import datetime, timezone
        with sqlite3.connect(self.path) as db: db.execute("INSERT INTO routing_decisions(request_id,model,reason,created_at) VALUES(?,?,?,?)",(request_id,model,reason,datetime.now(timezone.utc).isoformat()))
    def save_admission(self, request_id, admitted, reason):
        from datetime import datetime, timezone
        with sqlite3.connect(self.path) as db: db.execute("INSERT INTO admission_decisions(request_id,admitted,reason,created_at) VALUES(?,?,?,?)",(request_id,int(admitted),reason,datetime.now(timezone.utc).isoformat()))
    def save_telemetry(self, row, active, waiting, workers):
        with sqlite3.connect(self.path) as db: db.execute("INSERT INTO system_telemetry(timestamp,cpu_percent,ram_percent,ram_used_gb,gpu_utilization,gpu_memory_used_gb,gpu_memory_total_gb,active_requests,waiting_requests,active_workers) VALUES(?,?,?,?,?,?,?,?,?,?)",(row["timestamp"],row["cpu_percent"],row["ram_percent"],row["ram_used_gb"],row["gpu_utilization"],row["gpu_memory_used_gb"],row["gpu_memory_total_gb"],active,waiting,workers))
    def save_experiment(self, experiment_id, config, summary):
        import json
        from datetime import datetime, timezone
        with sqlite3.connect(self.path) as db: db.execute("INSERT OR REPLACE INTO experiment_runs(experiment_id,started_at,config,summary) VALUES(?,?,?,?)",(experiment_id,datetime.now(timezone.utc).isoformat(),json.dumps(config),json.dumps(summary)))
    def get_request(self, request_id):
        with sqlite3.connect(self.path) as db:
            db.row_factory=sqlite3.Row
            row=db.execute("SELECT * FROM requests WHERE request_id=?",(request_id,)).fetchone()
            return dict(row) if row else None
    def rows(self, table: str, limit=100):
        allowed={"requests","inference_runs","routing_decisions","admission_decisions","system_telemetry","experiment_runs","model_quality_evaluations","model_benchmark_runs","model_routing_experiments"}
        if table not in allowed: raise ValueError("Invalid table")
        with sqlite3.connect(self.path) as db:
            db.row_factory=sqlite3.Row
            return [dict(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY rowid DESC LIMIT ?",(limit,))]
    def recent_mean_throughput(self, limit: int = 100) -> float | None:
        """Return mean measured output throughput from recent successful runs."""
        with sqlite3.connect(self.path) as db:
            row = db.execute("SELECT AVG(tokens_per_second) FROM (SELECT tokens_per_second FROM inference_runs WHERE success=1 AND tokens_per_second>0 ORDER BY run_id DESC LIMIT ?)", (limit,)).fetchone()
            return float(row[0]) if row and row[0] is not None else None
    def model_history(self) -> dict[str, dict]:
        with sqlite3.connect(self.path) as db:
            db.row_factory=sqlite3.Row
            rows=db.execute("SELECT model, AVG(backend_duration_ms) latency, AVG(tokens_per_second) tps, AVG(output_tokens) output_tokens FROM inference_runs WHERE success=1 AND model IS NOT NULL GROUP BY model").fetchall()
            quality=db.execute("SELECT model,task_type,metric,AVG(score) score FROM model_quality_evaluations GROUP BY model,task_type,metric").fetchall()
            resources=db.execute("SELECT model,AVG(cpu_percent) cpu,AVG(ram_used_gb) ram,MAX(gpu_utilization) gpu_util,MAX(gpu_memory_used_gb) gpu_mem,MAX(gpu_memory_total_gb) gpu_total FROM model_benchmark_runs GROUP BY model").fetchall()
        result={r["model"]:{"average_latency_ms":r["latency"],"average_output_tokens":r["output_tokens"],"output_tokens_per_second":r["tps"],"quality_scores":{},"resource_observations":{}} for r in rows}
        for r in quality:
            task={"exact_match":"general","token_f1":"general","code":"coding","summarization":"summarization"}.get(r["task_type"],r["task_type"])
            result.setdefault(r["model"],{"quality_scores":{},"resource_observations":{}})["quality_scores"].setdefault(task,{})[r["metric"]]=r["score"]
        for r in resources:
            result.setdefault(r["model"],{"quality_scores":{},"resource_observations":{}})["resource_observations"]={"average_system_cpu_percent":r["cpu"],"average_system_ram_used_gb":r["ram"],"system_gpu_utilization_peak":r["gpu_util"],"system_gpu_memory_used_peak_gb":r["gpu_mem"],"system_gpu_memory_total_gb":r["gpu_total"]}
        return result
    def save_quality_evaluation(self, model, task_type, metric, score, prompt_id=None):
        from datetime import datetime, timezone
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO model_quality_evaluations(model,task_type,metric,score,prompt_id,created_at) VALUES(?,?,?,?,?,?)",(model,task_type,metric,score,prompt_id,datetime.now(timezone.utc).isoformat()))
    def save_benchmark_run(self,row):
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO model_benchmark_runs(benchmark_id,seed,model,task_type,prompt_id,backend,total_latency_ms,ttft_ms,input_tokens,output_tokens,output_tokens_per_second,cpu_percent,ram_used_gb,ram_percent,gpu_utilization,gpu_memory_used_gb,gpu_memory_total_gb,answer,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",tuple(row.get(k) for k in ("benchmark_id","seed","model","task_type","prompt_id","backend","total_latency_ms","ttft_ms","input_tokens","output_tokens","output_tokens_per_second","cpu_percent","ram_used_gb","ram_percent","gpu_utilization","gpu_memory_used_gb","gpu_memory_total_gb","answer","created_at")))
    def save_model_routing_experiment(self,experiment_id,configuration,mode,model,started_at,completed_at,config,summary):
        import json
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT OR REPLACE INTO model_routing_experiments VALUES(?,?,?,?,?,?,?,?)",(experiment_id,configuration,mode,model,started_at,completed_at,json.dumps(config),json.dumps(summary)))
    def link_model_routing_request(self,experiment_id,configuration,sequence,request_id):
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT OR REPLACE INTO model_routing_experiment_requests VALUES(?,?,?,?)",(experiment_id,configuration,sequence,request_id))
    def model_routing_requests(self,experiment_id,configuration):
        with sqlite3.connect(self.path) as db:
            db.row_factory=sqlite3.Row
            return [dict(r) for r in db.execute("SELECT l.sequence,r.request_id,r.status,r.task_type,r.model selected_model,r.routing_reason,r.error,r.submitted_at,ir.dispatch_at,ir.completion_at,ir.queue_wait_ms,ir.end_to_end_ms,ir.backend_duration_ms,ir.success FROM model_routing_experiment_requests l JOIN requests r USING(request_id) LEFT JOIN inference_runs ir USING(request_id) WHERE l.experiment_id=? AND l.configuration=? ORDER BY ir.dispatch_at,l.sequence",(experiment_id,configuration))]
