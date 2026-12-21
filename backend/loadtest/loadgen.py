import argparse
import asyncio
import csv
import os
import random
import time
import uuid
import httpx
import numpy as np


def gen(n, seed, floor):
    r = random.Random(seed)
    for _ in range(n):
        yield {
            "request_id": str(uuid.UUID(int=r.getrandbits(128))),
            "publisher_id": f"p{r.randint(1, 10)}",
            "geo": r.choice(["US", "UK", "DE", "IN"]),
            "device": r.choice(["ctv", "mobile_app", "mobile_web", "desktop"]),
            "hour": r.randint(0, 23),
            "floor": floor,
        }


async def open_loop(cli, rate, duration, gen_iter):
    start = time.perf_counter()
    nxt = start
    tasks = []
    for body in gen_iter:
        if time.perf_counter() - start >= duration:
            break
        tasks.append(asyncio.create_task(cli.post("/bid", json=body)))
        nxt += 1.0 / rate
        await asyncio.sleep(max(0.0, nxt - time.perf_counter()))
    await asyncio.gather(*tasks, return_exceptions=True)


async def main(a):
    lat, filled, errors = [], 0, 0
    sem = asyncio.Semaphore(a.concurrency)
    limits = httpx.Limits(
        max_connections=a.concurrency,
        max_keepalive_connections=a.concurrency,
    )
    async with httpx.AsyncClient(base_url=a.url, limits=limits, timeout=10) as cli:
        if a.rate is not None and a.duration is not None:
            await open_loop(cli, a.rate, a.duration, gen(int(a.rate * a.duration * 2), a.seed, a.floor))
            return

        async def one(i, body):
            nonlocal filled, errors
            async with sem:
                t0 = time.perf_counter()
                try:
                    r = await cli.post("/bid", json=body)
                    r.raise_for_status()
                    ok = r.json()["filled"]
                except Exception:
                    errors += 1
                    return
                if i >= a.warmup:
                    lat.append((time.perf_counter() - t0) * 1000)
                    filled += ok

        t_start = None
        tasks = []
        for i, body in enumerate(gen(a.n, a.seed, a.floor)):
            tasks.append(asyncio.create_task(one(i, body)))
            if i == a.warmup:
                t_start = time.perf_counter()
        await asyncio.gather(*tasks)
    wall = time.perf_counter() - (t_start or time.perf_counter())
    L = np.array(lat)
    row = {
        "config": a.config,
        "n": len(L),
        "concurrency": a.concurrency,
        "throughput_rps": round(len(L) / wall, 1),
        "p50_ms": round(float(np.percentile(L, 50)), 1),
        "p95_ms": round(float(np.percentile(L, 95)), 1),
        "p99_ms": round(float(np.percentile(L, 99)), 1),
        "errors": errors,
        "fill_rate": round(filled / len(L), 4) if len(L) else 0.0,
    }
    print(row)
    os.makedirs("results", exist_ok=True)
    new = not os.path.exists("results/benchmarks.csv")
    with open("results/benchmarks.csv", "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=row.keys())
        if new:
            w.writeheader()
        w.writerow(row)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--concurrency", type=int, default=200)
    ap.add_argument("--warmup", type=int, default=500)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--floor", type=float, default=1.0)
    ap.add_argument("--config", required=True)
    ap.add_argument("--rate", type=float, default=None)
    ap.add_argument("--duration", type=float, default=None)
    asyncio.run(main(ap.parse_args()))
