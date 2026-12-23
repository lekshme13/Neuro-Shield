"""Grouped development folds for the shortlist. The original test rows are excluded."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import KFold, train_test_split
from threadpoolctl import threadpool_limits

from benchmark_unsw import FILES, NORMAL, SEED, build_encoder, choose_cutoff, grouped_split, load_flows
from research_unsw import WEIGHTED, decisions, estimator, evaluate, training_weights

CANDIDATES = ("XGBoost binary", "XGBoost multiclass", WEIGHTED)
BUDGETS = (5, 3)


def development_folds(groups, development):
    keys = np.unique(groups[development])
    splitter = KFold(n_splits=3, shuffle=True, random_state=SEED + 10)
    for i, (remaining, held) in enumerate(splitter.split(keys)):
        fit, calibrate = train_test_split(keys[remaining], test_size=0.2, random_state=SEED + 11 + i)
        yield tuple(development[np.isin(groups[development], part)] for part in (fit, calibrate, keys[held]))


def fit_candidate(name, x, types):
    binary = name == CANDIDATES[0]
    classes = np.array([NORMAL, "Attack"] if binary else [NORMAL, *sorted(set(types) - {NORMAL})])
    target = (types != NORMAL).astype(int) if binary else pd.Categorical(types, categories=classes).codes.astype(int)
    model = estimator(WEIGHTED if name == WEIGHTED else "XGBoost")
    if name == WEIGHTED:
        model.fit(pd.DataFrame(x), target, sample_weight=training_weights(target))
    else:
        model.fit(x, target)
    if not np.array_equal(model.classes_, np.arange(len(classes))):
        raise ValueError("Class order mismatch.")
    return model, classes


def predict_candidate(name, model, x):
    return model.predict_proba(pd.DataFrame(x) if name == WEIGHTED else x)


def run(features, types):
    groups, parts = grouped_split(features)
    development = np.concatenate([parts["train"], parts["validation"]])
    if np.intersect1d(groups[development], groups[parts["test"]]).size:
        raise ValueError("Test group overlap")
    report = {"files": FILES, "excluded_test_rows": len(parts["test"]), "folds": []}
    for number, (train, calibration, held) in enumerate(development_folds(groups, development), 1):
        fold = {"number": number, "training": len(train), "calibration": len(calibration),
                "normal": int((types[held] == NORMAL).sum()), "attacks": int((types[held] != NORMAL).sum()),
                "models": {}}
        encoder = build_encoder()
        x = encoder.fit_transform(features.iloc[train])
        other = encoder.transform(features.iloc[np.concatenate([calibration, held])])
        n = len(calibration)
        for name in CANDIDATES:
            print("Fold", number, name, flush=True)
            with threadpool_limits(limits=1, user_api="blas"):
                model, classes = fit_candidate(name, x, types[train])
                scores, names = decisions(predict_candidate(name, model, other), classes)
            if len(classes) > 2 and set(types[held]) != set(classes):
                raise ValueError("Missing category in fold")
            results = {}
            for budget in BUDGETS:
                cutoff = choose_cutoff(scores[:n][types[calibration] == NORMAL], budget)
                result = evaluate(types[held], scores[n:], None if names is None else names[n:], cutoff)
                result["cutoff"] = cutoff / 10000 if cutoff <= 10000 else None
                result["calibration_false_alerts"] = int(np.sum((scores[:n] >= cutoff) & (types[calibration] == NORMAL)))
                result["calibration_normal"] = int((types[calibration] == NORMAL).sum())
                results[str(budget)] = result
                print(f"  {budget}/1000: recall {result['recall']:.2%}, false per 1000 "
                      f"{result['false_alerts_per_1000_normal']:.2f}", flush=True)
            fold["models"][name] = results
        report["folds"].append(fold)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/unsw-nb15"))
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        parser.error("Choose a new report filename.")
    results = run(*load_flows(args.data))
    with args.report.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(results, stream, indent=2, allow_nan=False)
        stream.write("\n")
