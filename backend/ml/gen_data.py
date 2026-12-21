import math
import os
import random
import uuid
import pandas as pd
from app.auction import resolve
from app.bidders import BIDDERS
from app.models import BidRequest

TIMEOUT_S = 0.050
GEOS = ["US", "UK", "DE", "IN"]
DEVS = ["ctv", "mobile_app", "mobile_web", "desktop"]
PUBS = [f"p{i}" for i in range(1, 11)]


def latency_seeded(rid: str, name: str) -> float:
    r = random.Random(f"{rid}-{name}-lat")
    if r.random() < 0.03:
        return r.uniform(0.080, 0.150)
    return min(0.045, r.lognormvariate(math.log(0.020), 0.35))


def simulate(req: BidRequest):
    res = []
    for b in BIDDERS:
        lat = latency_seeded(req.request_id, b.name)
        timed_out = lat > TIMEOUT_S
        res.append((b.name, None if timed_out else b.value(req), min(lat, TIMEOUT_S) * 1000, timed_out))
    return res, *resolve(res, req.floor)


def requests(n: int, seed: int):
    r = random.Random(seed)
    for _ in range(n):
        yield dict(
            request_id=str(uuid.UUID(int=r.getrandbits(128))),
            publisher_id=r.choice(PUBS),
            geo=r.choice(GEOS),
            device=r.choice(DEVS),
            hour=r.randint(0, 23),
        )


def make(n: int, seed: int, floor_fn) -> pd.DataFrame:
    rows = []
    fr = random.Random(seed + 1)
    for d in requests(n, seed):
        d["floor"] = floor_fn(fr, d)
        _, winner, price = simulate(BidRequest(**d))
        rows.append({**d, "filled": winner is not None, "price": price or 0.0})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    os.makedirs("data", exist_ok=True)
    train = make(100_000, 1, lambda fr, d: round(fr.uniform(0.05, 3.5), 2))
    train.to_parquet("data/train.parquet")
    tune = make(50_000, 2, lambda fr, d: 1.0)
    tune.to_parquet("data/tune_base.parquet")
    print("Generated data/train.parquet:", len(train), "rows; data/tune_base.parquet:", len(tune), "rows")
