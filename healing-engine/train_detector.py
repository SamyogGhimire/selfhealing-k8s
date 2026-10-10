"""Learn what normal looks like and save an Isolation Forest model.

Run while the cluster is healthy and the load generator is running:
    .venv/bin/python train_detector.py --minutes 10
"""

import argparse
import asyncio
import time

import httpx
from sklearn.ensemble import IsolationForest

from app import config, features, metrics, ml_detector


async def collect(minutes: float, interval_s: float):
    rows = []
    deadline = time.time() + minutes * 60
    async with httpx.AsyncClient() as client:
        while time.time() < deadline:
            for svc in config.SERVICES:
                snap = await metrics.snapshot(svc, client)
                if snap["has_data"] and snap["request_rate"] > 0:
                    rows.append(features.to_vector(snap))
            await asyncio.sleep(interval_s)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=float, default=10)
    parser.add_argument("--interval", type=float, default=3)
    args = parser.parse_args()

    rows = asyncio.run(collect(args.minutes, args.interval))
    if len(rows) < 100:
        raise SystemExit(f"only {len(rows)} usable samples; run the load generator and retry")
    model = IsolationForest(n_estimators=150, contamination=0.02, random_state=42)
    model.fit(rows)
    ml_detector.save(model)
    print(f"trained on {len(rows)} normal samples -> {ml_detector.MODEL_PATH}")


if __name__ == "__main__":
    main()
