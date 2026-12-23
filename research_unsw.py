"""Four staged UNSW-NB15 experiments. Report all candidates without choosing a winner."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import f1_score
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from benchmark_unsw import (
    CATEGORIES, FILES, FOREST, NORMAL, SEED, build_encoder, choose_cutoff,
    grouped_split, load_flows, metrics,
)

LIMIT = 5
TREES = ("Random Forest", "XGBoost", "LightGBM", "CatBoost")
WEIGHTED = "Weighted LightGBM"
NEURAL = "Neural network"
VOTERS = (*TREES, NEURAL)
BOOST = dict(n_estimators=100, learning_rate=0.1, max_depth=6, random_state=SEED, n_jobs=2)


def estimator(name):
    if name == "Random Forest":
        return RandomForestClassifier(**FOREST)
    if name == "XGBoost":
        from xgboost import XGBClassifier
        return XGBClassifier(**BOOST, tree_method="hist")
    if name in ("LightGBM", WEIGHTED):
        from lightgbm import LGBMClassifier
        return LGBMClassifier(**BOOST, verbosity=-1, deterministic=True, force_col_wise=True)
    if name == "CatBoost":
        from catboost import CatBoostClassifier
        return CatBoostClassifier(
            iterations=BOOST["n_estimators"], depth=BOOST["max_depth"],
            learning_rate=BOOST["learning_rate"], random_seed=SEED,
            thread_count=2, verbose=False, allow_writing_files=False,
        )
    if name == NEURAL:
        return MLPClassifier(hidden_layer_sizes=(64, 32), batch_size=512, random_state=SEED,
                             max_iter=25, learning_rate_init=0.002, early_stopping=False)
    raise ValueError(f"Unknown estimator {name}")


def training_weights(labels):
    # Temper inverse frequency so the smallest class cannot dominate the loss.
    weights = 1 / np.sqrt(np.bincount(labels)[labels])
    return weights / weights.mean()


def decisions(probabilities, classes):
    values = np.asarray(probabilities, dtype=float)
    if (values.ndim != 2 or values.shape[1] != len(classes) or
            not np.isfinite(values).all() or (values < 0).any() or
            not np.allclose(values.sum(axis=1), 1, atol=1e-5)):
        raise ValueError("Invalid class probabilities.")
    # Class 0 is always normal. Rank the attack types independently of the alert decision.
    scores = np.floor(np.clip(values[:, 1:].sum(axis=1), 0, 1) * 10000 + 0.5).astype(int)
    names = classes[1:][values[:, 1:].argmax(axis=1)] if len(classes) > 2 else None
    return scores, names


def evaluate(types, scores, names, cutoff):
    result = metrics(types, scores, names, cutoff)
    if names is not None:
        predicted = np.where(scores >= cutoff, names, NORMAL)
        categories = sorted(set(types) - {NORMAL})
        per_type = f1_score(types, predicted, labels=categories, average=None, zero_division=0)
        for kind, value in zip(categories, per_type):
            result["by_attack"][kind]["f1"] = float(value)
        result["attack_macro_f1"] = float(per_type.mean())
    return result


def run(features, types):
    groups, parts = grouped_split(features)
    train, valid, test = (parts[k] for k in ("train", "validation", "test"))
    if len(np.unique(groups)) != sum(len(np.unique(groups[rows])) for rows in parts.values()):
        raise ValueError("Overlapping groups.")
    if set(features) & {"id", "attack_cat", "label"}:
        raise ValueError("A label or identifier is present in the model inputs.")
    attack_types = sorted(set(types[train]) - {NORMAL})
    classes = np.array([NORMAL, *attack_types])
    if len(classes) != 10:
        raise ValueError("Expected normal traffic and nine attack types in training.")
    encoded = pd.Categorical(types[train], categories=classes).codes.astype(int)
    if (encoded < 0).any() or not (encoded == 0).any():
        raise ValueError("Missing or unexpected training labels.")
    binary_classes = np.array([NORMAL, "Attack"])
    # Reuse the original forest's training-only one-hot transformation.
    encoder = build_encoder()
    x = encoder.fit_transform(features.iloc[train])
    # Predict on both partitions in one pass. Only validation labels set the thresholds.
    hold = encoder.transform(features.iloc[np.concatenate([valid, test])])
    report = {
        "dataset_sha256": FILES, "seed": SEED, "validation_limit_per_1000": LIMIT,
        "versions": {p: version(p) for p in ("scikit-learn", "numpy", "pandas", "xgboost",
                                             "lightgbm", "catboost", "threadpoolctl")},
        "training_counts": dict(zip(classes.tolist(), np.bincount(encoded).tolist())),
        "partitions": {k: len(v) for k, v in parts.items()},
        "encoded_features": x.shape[1], "ensemble_members": list(VOTERS),
        "models": {},
    }
    pending = {}
    votes = np.zeros((len(hold), len(classes)), dtype=np.float64)

    def register(key, probabilities, labels):
        scores, names = decisions(probabilities, labels)
        n = len(valid)
        cutoff = choose_cutoff(scores[:n][types[valid] == NORMAL], LIMIT)
        validation = evaluate(types[valid], scores[:n], None if names is None else names[:n], cutoff)
        report["models"][key] = {
            "cutoff": cutoff / 10000 if cutoff <= 10000 else None,
            "validation": validation,
        }
        pending[key] = (scores[n:], None if names is None else names[n:], cutoff)
        print(f"{key}: validation recall {validation['recall']:.2%}", flush=True)

    for name in (*TREES, WEIGHTED, NEURAL):
        for binary in ([True, False] if name in TREES else [False]):
            key = name + (" / binary" if binary else " / multiclass")
            print("Training", key, flush=True)
            labels = binary_classes if binary else classes
            y = (encoded != 0).astype(int) if binary else encoded
            model = estimator(name)
            kwargs = {"sample_weight": training_weights(y)} if name == WEIGHTED else {}
            fit_data, prediction_data = x, hold
            if name in ("LightGBM", WEIGHTED):
                fit_data, prediction_data = pd.DataFrame(x), pd.DataFrame(hold)
            if name == NEURAL:
                # Numeric inputs occupy the last columns after one-hot encoding.
                numeric = features.shape[1] - len(CATEGORIES)
                fit_data, prediction_data = x.copy(), hold.copy()
                scaler = StandardScaler()
                fit_data[:, -numeric:] = scaler.fit_transform(np.log1p(x[:, -numeric:]))
                prediction_data[:, -numeric:] = scaler.transform(np.log1p(hold[:, -numeric:]))
            with threadpool_limits(limits=1, user_api="blas"):
                model.fit(fit_data, y, **kwargs)
                if not np.array_equal(model.classes_, np.arange(len(labels))):
                    raise ValueError("Class order mismatch.")
                probs = model.predict_proba(prediction_data)
            register(key, probs, labels)
            if name == NEURAL:
                report["neural_epochs"] = int(model.n_iter_)
            if not binary and name in VOTERS:
                votes += probs
            del model, fit_data, prediction_data, probs

    register("Soft vote / multiclass", votes / len(VOTERS), classes)
    for key, (scores, names, cutoff) in pending.items():
        report["models"][key]["test"] = evaluate(types[test], scores, names, cutoff)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/unsw-nb15"))
    parser.add_argument("--report", type=Path, required=True, help="New JSON report path")
    args = parser.parse_args()
    if args.report.exists():
        parser.error("Choose a new report filename.")
    result = run(*load_flows(args.data))
    output = json.dumps(result, indent=2, allow_nan=False)
    with args.report.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(output + "\n")
    print("Saved", args.report)


if __name__ == "__main__":
    main()
