"""Reproducible synthetic local workload generation."""
from __future__ import annotations
import csv, random
from pathlib import Path

TEMPLATES={"short":["Explain {topic} in one sentence.","What is {topic}?"],"long":["Provide a detailed explanation of {topic}, including background, examples, tradeoffs, and a concise conclusion."],"coding":["Write a Python function to {topic} and explain its complexity."],"summary":["Summarize the key ideas behind {topic} for a beginner."]}
TOPICS=["concurrent scheduling","database indexing","weather forecasting","graph traversal","memory management","distributed inference"]
SCENARIOS=("short","long","mixed","priorities","deadlines","burst","overload","recovery")
class WorkloadGenerator:
    def __init__(self, seed=42): self.random=random.Random(seed)
    def generate(self, count=100, arrival_rate=1.0, pattern="constant", mix=None):
        mix=mix or ["short","long","coding","summary"]
        elapsed=0.0
        for index in range(count):
            kind=self.random.choice(mix); prompt=self.random.choice(TEMPLATES[kind]).format(topic=self.random.choice(TOPICS))
            interval=self.random.expovariate(arrival_rate) if pattern=="poisson" else 1/max(arrival_rate,.001)
            elapsed+=interval
            yield {"request_id":f"synthetic-{index:05d}","user_id":f"user-{self.random.randint(1,20):03d}","task_type":kind,"prompt":prompt,
                   "input_tokens":max(1,len(prompt.split())),"max_output_tokens":256,"estimated_output_tokens":self.random.choice([32,64,128,192]),
                   "complexity_score":self.random.random(),"priority":self.random.randint(0,5),"arrival_offset_ms":int(elapsed*1000)}
    def generate_scenario(self, scenario="mixed", count=100, arrival_rate=1.0):
        """Create a seeded arrival trace for one named experiment scenario."""
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown scenario {scenario!r}; choose from {', '.join(SCENARIOS)}")
        if count < 1 or arrival_rate <= 0:
            raise ValueError("count and arrival_rate must be positive")
        elapsed=0.0
        for index in range(count):
            kind = {"short":"short","long":"long"}.get(scenario)
            if kind is None:
                kind = self.random.choice(["short","long","coding","summary"])
            prompt=self.random.choice(TEMPLATES[kind]).format(topic=self.random.choice(TOPICS))
            if scenario == "burst":
                interval = 0.02 if index % 10 else (3.0 / arrival_rate)
            elif scenario == "overload":
                interval = 0.05
            elif scenario == "recovery":
                interval = 0.05 if index < count // 2 else 1.0 / arrival_rate
            else:
                interval = 1.0 / arrival_rate
            elapsed += interval
            if scenario == "short": output_tokens = 32
            elif scenario == "long": output_tokens = 512
            else: output_tokens = self.random.choice([32,64,128,256,512])
            deadline = self.random.choice([800,1500,3000,8000,15000]) if scenario == "deadlines" or (scenario in {"mixed","burst","overload","recovery"} and self.random.random() < .35) else None
            yield {"request_id":f"synthetic-{index:05d}","user_id":f"user-{self.random.randint(1,20):03d}","task_type":kind,
                   "prompt":prompt,"input_tokens":max(1,len(prompt)//4),"max_output_tokens":output_tokens,
                   "estimated_output_tokens":output_tokens,"complexity_score":self.random.random(),
                   "priority":self.random.randint(0,10),"deadline_ms":deadline,"arrival_offset_ms":int(elapsed*1000)}
    def save_csv(self, rows, path):
        path=Path(path); path.parent.mkdir(parents=True,exist_ok=True); rows=list(rows)
        with path.open("w",newline="",encoding="utf-8") as stream:
            if rows:
                writer=csv.DictWriter(stream,fieldnames=rows[0].keys()); writer.writeheader(); writer.writerows(rows)
