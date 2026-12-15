"""Run a default 100-request comparison using the live local service."""
import argparse, asyncio, json, sys
from pathlib import Path
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

async def main():
    from app.experiments.workload_generator import SCENARIOS
    parser=argparse.ArgumentParser(); parser.add_argument("--count",type=int,default=100); parser.add_argument("--arrival-rate",type=float,default=1.0)
    parser.add_argument("--repetitions",type=int,default=1); parser.add_argument("--scenario",choices=SCENARIOS,default="mixed"); parser.add_argument("--seed",type=int,default=42)
    args=parser.parse_args()
    async with httpx.AsyncClient(timeout=20) as client:
        response=await client.post("http://127.0.0.1:8000/api/v1/experiments/run",params={"count":args.count,"arrival_rate":args.arrival_rate,"repetitions":args.repetitions,"scenario":args.scenario,"seed":args.seed})
        response.raise_for_status(); experiment=response.json()["experiment_id"]
        print("Started experiment",experiment)
        while True:
            status=(await client.get(f"http://127.0.0.1:8000/api/v1/experiments/{experiment}")).json()
            if status["status"]!="RUNNING": print(json.dumps(status,indent=2)); break
            await asyncio.sleep(2)
if __name__=="__main__": asyncio.run(main())
