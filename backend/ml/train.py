import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve
from sklearn.metrics import brier_score_loss, log_loss, mean_absolute_error, roc_auc_score
from sklearn.model_selection import train_test_split
from xgboost import XGBClassifier, XGBRegressor

CATS = {
    "publisher_id": [f"p{i}" for i in range(1, 11)],
    "geo": ["US", "UK", "DE", "IN"],
    "device": ["ctv", "mobile_app", "mobile_web", "desktop"],
}
FEATS = ["publisher_id", "geo", "device", "hour", "floor"]


def prep(df: pd.DataFrame) -> pd.DataFrame:
    X = df[FEATS].copy()
    for c, cats in CATS.items():
        X[c] = pd.Categorical(X[c], categories=cats)
    return X


def main():
    os.makedirs("ml", exist_ok=True)
    os.makedirs("results", exist_ok=True)
    with open("ml/cats.json", "w") as f:
        json.dump(CATS, f)

    df = pd.read_parquet("data/train.parquet")
    tr, te = train_test_split(df, test_size=0.2, random_state=0)  # split by request
    Xtr, Xte = prep(tr), prep(te)

    clf = XGBClassifier(
        tree_method="hist",
        enable_categorical=True,
        n_estimators=600,
        learning_rate=0.05,
        max_depth=5,
        subsample=0.8,
        colsample_bytree=0.8,
        eval_metric="logloss",
        early_stopping_rounds=30,
        monotone_constraints={"floor": -1},
    )
    clf.fit(Xtr, tr.filled.astype(int), eval_set=[(Xte, te.filled.astype(int))], verbose=False)
    p = clf.predict_proba(Xte)[:, 1]
    m = {
        "auc": float(roc_auc_score(te.filled, p)),
        "logloss": float(log_loss(te.filled, p)),
        "brier": float(brier_score_loss(te.filled, p)),
        "base_rate": float(te.filled.mean()),
    }

    trf, tef = tr[tr.filled], te[te.filled]
    reg = XGBRegressor(
        tree_method="hist",
        enable_categorical=True,
        n_estimators=600,
        learning_rate=0.05,
        max_depth=5,
        subsample=0.8,
        early_stopping_rounds=30,
    )
    reg.fit(prep(trf), trf.price, eval_set=[(prep(tef), tef.price)], verbose=False)
    m["price_mae"] = float(mean_absolute_error(tef.price, reg.predict(prep(tef))))
    m["price_mae_baseline_mean"] = float(mean_absolute_error(tef.price, np.full(len(tef), trf.price.mean())))

    clf.save_model("ml/clf.json")
    reg.save_model("ml/reg.json")
    with open("results/metrics.json", "w") as f:
        json.dump(m, f, indent=2)
    print(m)

    fy, fx = calibration_curve(te.filled, p, n_bins=15)
    plt.figure(figsize=(6, 5))
    plt.plot(fx, fy, "o-", label="model")
    plt.plot([0, 1], [0, 1], "--", label="perfect")
    plt.xlabel("predicted P(fill)")
    plt.ylabel("observed fill rate")
    plt.legend()
    plt.tight_layout()
    plt.savefig("results/calibration.png", dpi=150)


if __name__ == "__main__":
    main()
