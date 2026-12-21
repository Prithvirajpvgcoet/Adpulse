import json
from itertools import product
import numpy as np
import pandas as pd
from xgboost import XGBClassifier, XGBRegressor

with open("ml/cats.json") as f:
    CATS = json.load(f)
KEYS = ["publisher_id", "geo", "device", "hour"]
FEATS = KEYS + ["floor"]


def main():
    clf = XGBClassifier()
    clf.load_model("ml/clf.json")
    reg = XGBRegressor()
    reg.load_model("ml/reg.json")

    segs = pd.DataFrame(
        product(CATS["publisher_id"], CATS["geo"], CATS["device"], range(24)),
        columns=KEYS,
    )
    grid = pd.DataFrame({"floor": np.round(np.arange(0.10, 3.001, 0.05), 2)})
    X = segs.merge(grid, how="cross")
    for c in CATS:
        X[c] = pd.Categorical(X[c], categories=CATS[c])

    X["p"] = clf.predict_proba(X[FEATS])[:, 1]
    X["px"] = reg.predict(X[FEATS])
    X["rev"] = X.p * X.px

    # smooth over neighbouring floors so one noisy spike does not win the argmax
    X["rev_s"] = X.groupby(KEYS, observed=True).rev.transform(
        lambda s: s.rolling(3, center=True, min_periods=1).mean()
    )
    best = X.loc[X.groupby(KEYS, observed=True).rev_s.idxmax(), KEYS + ["floor", "p", "rev"]]
    table = {
        f"{r.publisher_id}|{r.geo}|{r.device}|{r.hour}": {
            "floor": float(r.floor),
            "p_fill": round(float(r.p), 4),
            "expected_revenue": round(float(r.rev), 4),
        }
        for r in best.itertuples()
    }

    by_gd = X.groupby(["geo", "device", "floor"], observed=True)[["p", "rev"]].mean().reset_index()
    gd = by_gd.loc[by_gd.groupby(["geo", "device"], observed=True).rev.idxmax()]
    table.update({
        f"{r.geo}|{r.device}": {
            "floor": float(r.floor),
            "p_fill": round(float(r.p), 4),
            "expected_revenue": round(float(r.rev), 4),
        }
        for r in gd.itertuples()
    })

    by_glob = X.groupby("floor")[["p", "rev"]].mean()
    glob_floor = float(by_glob["rev"].idxmax())
    table["*"] = {
        "floor": glob_floor,
        "p_fill": round(float(by_glob.loc[glob_floor, "p"]), 4),
        "expected_revenue": round(float(by_glob.loc[glob_floor, "rev"]), 4),
    }

    with open("ml/floor_table.json", "w") as f:
        json.dump(table, f)
    print(len(table), "entries; global default", glob_floor)


if __name__ == "__main__":
    main()
