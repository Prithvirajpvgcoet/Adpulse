import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from app.floor import lookup
from app.models import BidRequest
from ml.gen_data import requests, simulate


def revenue_stream(n: int, seed: int, floor_fn) -> pd.DataFrame:
    out = []
    for d in requests(n, seed):  # identical requests, identical bids, identical timeouts
        d["floor"] = floor_fn(d)
        _, w, price = simulate(BidRequest(**d))
        out.append((d["request_id"], d["geo"], d["device"], w is not None, price or 0.0))
    return pd.DataFrame(out, columns=["rid", "geo", "device", "filled", "rev"])


def tune_baselines(n_tune: int = 50_000, seed: int = 2):
    grid = np.round(np.arange(0.10, 3.01, 0.10), 2)
    reqs = list(requests(n_tune, seed))
    best_rev, best_floor = -1.0, 1.0
    seg_rows = []
    for fl in grid:
        tot = 0.0
        for d in reqs:
            req = BidRequest(**{**d, "floor": float(fl)})
            _, _, price = simulate(req)
            p = price or 0.0
            tot += p
            seg_rows.append((d["geo"], d["device"], float(fl), p))
        mean_rev = tot / len(reqs)
        if mean_rev > best_rev:
            best_rev, best_floor = mean_rev, float(fl)

    sdf = pd.DataFrame(seg_rows, columns=["geo", "device", "floor", "rev"])
    g = sdf.groupby(["geo", "device", "floor"])["rev"].mean().reset_index()
    best_seg_df = g.loc[g.groupby(["geo", "device"])["rev"].idxmax()]
    seg_map = {(r.geo, r.device): float(r.floor) for r in best_seg_df.itertuples()}
    return best_floor, seg_map


def boot_ci(a: pd.Series, b: pd.Series, B: int = 2000, seed: int = 0):
    rng = np.random.default_rng(seed)
    d = (a - b).to_numpy()
    n = len(d)
    gains = [d[rng.integers(0, n, n)].mean() * 1000 for _ in range(B)]
    return np.percentile(gains, [2.5, 97.5])


def main():
    os.makedirs("results", exist_ok=True)
    best_fixed, seg_map = tune_baselines()
    print(f"Tuned best_fixed={best_fixed}, segment floors={seg_map}")

    arms = {
        "fixed_1.0": lambda d: 1.0,
        "best_fixed": lambda d: best_fixed,
        "segment": lambda d: seg_map[(d["geo"], d["device"])],
        "model": lambda d: lookup(d["publisher_id"], d["geo"], d["device"], d["hour"]),
    }
    R = {k: revenue_stream(100_000, 3, f) for k, f in arms.items()}

    rows = []
    for k, df in R.items():
        rev_1k = round(float(df.rev.mean() * 1000), 2)
        fill = round(float(df.filled.mean()), 4)
        avg_p = round(float(df.rev[df.filled].mean()), 3)
        print(k, "rev/1k:", rev_1k, "fill:", fill, "avg price:", avg_p)
        rows.append({"arm": k, "rev_per_1k": rev_1k, "fill_rate": fill, "avg_price": avg_p})

    ci_fixed = boot_ci(R["model"].rev, R["best_fixed"].rev)
    ci_seg = boot_ci(R["model"].rev, R["segment"].rev)
    print("model - best_fixed 95% CI (rev per 1k):", ci_fixed)
    print("model - segment    95% CI (rev per 1k):", ci_seg)

    res_df = pd.DataFrame(rows)
    res_df.to_csv("results/ab.csv", index=False)

    plt.figure(figsize=(7, 4))
    plt.bar(res_df["arm"], res_df["rev_per_1k"], color=["#999", "#66a", "#4a8", "#27b"])
    plt.ylabel("Revenue per 1,000 requests")
    plt.title("Paired Offline A/B Simulation (100k requests, seed=3)")
    plt.tight_layout()
    plt.savefig("results/ab.png", dpi=150)


if __name__ == "__main__":
    main()
