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
            CREATE TABLE IF NOT EXISTS requests(request_id TEXT PRIMARY KEY, submitted_at TEXT, status TEXT, prompt TEXT, task_type TEXT, model TEXT, result TEXT, error TEXT);
            CREATE TABLE IF NOT EXISTS inference_runs(run_id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT, scheduling_policy TEXT, dispatch_at TEXT, completion_at TEXT, queue_wait_ms REAL, end_to_end_ms REAL, ttft_ms REAL, prompt_tokens INTEGER, output_tokens INTEGER, tokens_per_second REAL, success INTEGER, deadline_met INTEGER, FOREIGN KEY(request_id) REFERENCES requests(request_id));
            CREATE TABLE IF NOT EXISTS routing_decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT, model TEXT, reason TEXT, created_at TEXT);
            CREATE TABLE IF NOT EXISTS admission_decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT, admitted INTEGER, reason TEXT, created_at TEXT);
            CREATE TABLE IF NOT EXISTS system_telemetry(id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, cpu_percent REAL, ram_percent REAL, ram_used_gb REAL, gpu_utilization REAL, gpu_memory_used_gb REAL, gpu_memory_total_gb REAL, active_requests INTEGER, waiting_requests INTEGER, active_workers INTEGER);
            CREATE TABLE IF NOT EXISTS experiment_runs(experiment_id TEXT PRIMARY KEY, started_at TEXT, config TEXT, summary TEXT);
            """)
    def save_request(self, req):
        import json
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT OR REPLACE INTO requests VALUES(?,?,?,?,?,?,?,?)", (req.request_id,req.submitted_at.isoformat(),req.status.value,req.prompt,req.task_type,req.selected_model,json.dumps(req.result),req.error))
    def save_run(self, row):
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO inference_runs(request_id,scheduling_policy,dispatch_at,completion_at,queue_wait_ms,end_to_end_ms,ttft_ms,prompt_tokens,output_tokens,tokens_per_second,success,deadline_met) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", tuple(row.get(k) for k in ("request_id","scheduling_policy","dispatch_at","completion_at","queue_wait_ms","end_to_end_ms","ttft_ms","prompt_tokens","output_tokens","tokens_per_second","success","deadline_met")))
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
        allowed={"requests","inference_runs","routing_decisions","admission_decisions","system_telemetry","experiment_runs"}
        if table not in allowed: raise ValueError("Invalid table")
        with sqlite3.connect(self.path) as db:
            db.row_factory=sqlite3.Row
            return [dict(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY rowid DESC LIMIT ?",(limit,))]
    def recent_mean_throughput(self, limit: int = 100) -> float | None:
        """Return mean measured output throughput from recent successful runs."""
        with sqlite3.connect(self.path) as db:
            row = db.execute("SELECT AVG(tokens_per_second) FROM (SELECT tokens_per_second FROM inference_runs WHERE success=1 AND tokens_per_second>0 ORDER BY run_id DESC LIMIT ?)", (limit,)).fetchone()
            return float(row[0]) if row and row[0] is not None else None
