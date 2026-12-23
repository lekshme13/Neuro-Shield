"""Train and evaluate a binary detector followed by an attack-only classifier."""

import argparse
import gc
import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from benchmark_full import LABELS, PORTS, read_full, split_indices
from benchmark_unsw import CATEGORIES, SEED, build_encoder, choose_cutoff
from research_unsw import estimator, training_weights

BASELINE = Path(__file__).with_name("full-results.json")
METHODS = ("plain", "weighted", "expanded")
BUDGETS = (1, 3, 5)
FIXED = {"default": 5000, "strict_90": 9000, "strict_95": 9500, "strict_99": 9900}
RULES = (*FIXED, *(f"limit_{k}" for k in BUDGETS))
BATCH = 32000


def partition(groups, later, temporal):
    # Keep the original training sample and holdout. Calibrate only on unused
    # groups. Additional attack examples cannot overlap either evaluation set.
    train, test, _ = split_indices(groups, later, temporal)
    used = np.isin(groups, np.unique(groups[np.concatenate([train, test])]))
    unused = np.flatnonzero(~used)
    keys = np.unique(groups[unused])
    rng = np.random.default_rng(SEED + 27)
    selected = rng.choice(keys, len(keys) // 4, replace=False)
    is_calibration = np.isin(groups[unused], selected)
    return train, unused[is_calibration], unused[~is_calibration], test


def expanded_attacks(y, train, extra, cap=25000):
    rng = np.random.default_rng(SEED)
    pool = np.concatenate([train, extra])
    chosen = []
    for k in range(1, len(LABELS)):
        index = pool[y[pool] == k]
        chosen.append(rng.choice(index, min(len(index), cap), replace=False))
    return np.sort(np.concatenate(chosen))


def class_metrics(matrix):
    cm = np.asarray(matrix, dtype=np.int64)
    support = cm.sum(axis=1)
    if cm.shape != (10, 10) or (support == 0).any() or (cm < 0).any():
        raise ValueError("Need a valid confusion matrix with every category present.")
    recall = cm.diagonal() / support
    f1 = 2 * cm.diagonal() / (support + cm.sum(axis=0))
    alerts = int(support[0] - cm[0, 0])
    missed = int(cm[1:, 0].sum())
    return {
        "rows": int(cm.sum()), "correct": int(cm.trace()),
        "accuracy": float(cm.trace() / cm.sum()),
        "false_alerts": alerts, "false_per_1000_normal": float(1000 * alerts / support[0]),
        "missed_attacks": missed, "attack_detection": float(1 - missed / support[1:].sum()),
        "correct_type_fraction": float(cm.diagonal()[1:].sum() / support[1:].sum()),
        "mean_attack_recall": float(recall[1:].mean()), "attack_macro_f1": float(f1[1:].mean()),
        "macro_f1": float(f1.mean()), "balanced_accuracy": float(recall.mean()),
        "by_class": {
            name: {"rows": int(support[i]), "correct": int(cm[i, i]), "recall": float(recall[i]),
                   "f1": float(f1[i]), "predicted_normal": int(cm[i, 0])}
            for i, name in enumerate(LABELS)
        },
        "confusion_true_rows_predicted_columns": cm.tolist(),
    }


def measure(truth, predictions):
    if (len(truth) != len(predictions) or np.any((predictions < 0) | (predictions >= 10))
            or np.any((truth < 0) | (truth >= 10))):
        raise ValueError("Invalid ten-class labels.")
    count = np.bincount(truth.astype(np.int64) * 10 + predictions, minlength=100)
    return class_metrics(count.reshape(10, 10))


def detector_scores(model, x):
    raw = model.predict_proba(x)[:, 1].astype(float)
    if not np.all(np.isfinite(raw) & (raw >= 0) & (raw <= 1)):
        raise ValueError("Invalid detector score.")
    return np.floor(raw * 10000 + 0.5).astype(np.int32)


def route(classifier, x, scores, cutoff):
    indices = np.flatnonzero(scores >= cutoff)
    labels = np.zeros(len(scores), dtype=np.int8)
    if len(indices):
        predicted = classifier.predict(x[indices])
        if not np.isin(predicted, np.arange(9)).all():
            raise ValueError("Unexpected attack label.")
        labels[indices] = predicted.astype(np.int8) + 1
    return labels


def fit_models(features, y, train, extra, folder):
    encoder = build_encoder()
    x = encoder.fit_transform(features.iloc[train])
    detector = estimator("XGBoost")
    print("Training the detector", flush=True)
    detector.fit(x, (y[train] != 0).astype(int))
    detector.save_model(folder / "detector.ubj")
    del x
    models = {}
    counts = {}
    for name in METHODS:
        rows = expanded_attacks(y, train, extra) if name == "expanded" else train[y[train] > 0]
        target = y[rows].astype(int) - 1
        if not np.array_equal(np.unique(target), np.arange(9)):
            raise ValueError("Missing attack type in training.")
        counts[name] = np.bincount(target).tolist()
        print("Training", name, counts[name], flush=True)
        model = estimator("XGBoost")
        kwargs = {} if name == "plain" else {"sample_weight": training_weights(target)}
        model.fit(encoder.transform(features.iloc[rows]), target, **kwargs)
        model.save_model(folder / (name + ".ubj"))
        models[name] = model
    return encoder, detector, models, counts


def evaluate_rows(features, rows, y, encoder, detector, models, cutoffs=None):
    # Route once at the most permissive cutoff, then mask scores below stricter cutoffs.
    floor = min(cutoffs.values()) if cutoffs is not None else 0
    scores = np.empty(len(rows), dtype=np.int32)
    types = {name: np.empty(len(rows), dtype=np.int8) for name in models}
    for start in range(0, len(rows), BATCH):
        batch = slice(start, start + BATCH)
        x = encoder.transform(features.iloc[rows[batch]])
        scores[batch] = detector_scores(detector, x)
        for name, model in models.items():
            types[name][batch] = route(model, x, scores[batch], floor)
    truth = y[rows]
    if cutoffs is None:
        cutoffs = {f"limit_{k}": choose_cutoff(scores[truth == 0], k) for k in BUDGETS}
        cutoffs.update(FIXED)
    results = {}
    for name, predicted in types.items():
        results[name] = {rule: measure(truth, np.where(scores >= cutoff, predicted, 0))
                         for rule, cutoff in cutoffs.items()}
    return cutoffs, results


def experiment(features, y, groups, later, temporal, folder, baseline):
    train, calibration, extra, test = partition(groups, later, temporal)
    if (np.bincount(y[train]).tolist() != baseline["training_counts"] or
            len(test) != baseline["test_rows"]):
        raise ValueError("Baseline split changed.")
    folder.mkdir()
    encoder, detector, models, counts = fit_models(features, y, train, extra, folder)
    print("Calibrating cutoffs on", len(calibration), "rows", flush=True)
    cutoffs, validation = evaluate_rows(features, calibration, y, encoder, detector, models)
    metadata = {
        "fields": list(features), "categorical": CATEGORIES, "labels": LABELS,
        "levels": [a.tolist() for a in encoder.named_transformers_["categories"].categories_],
        "cutoffs_x10000": cutoffs, "methods": METHODS,
    }
    (folder / "schema.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print("Testing fixed thresholds", cutoffs, flush=True)
    _, results = evaluate_rows(features, test, y, encoder, detector, models, cutoffs)
    for name, rows in results.items():
        for rule, m in rows.items():
            print(name, rule, f"accuracy {m['accuracy']:.3%}, attack F1 {m['attack_macro_f1']:.4f}, "
                  f"false alerts per 1000 {m['false_per_1000_normal']:.2f}", flush=True)
    return {
        "detector_counts": np.bincount(y[train]).tolist(), "attack_training_counts": counts,
        "calibration_counts": np.bincount(y[calibration]).tolist(),
        "test_counts": np.bincount(y[test]).tolist(), "cutoffs_x10000": cutoffs,
        "baseline": class_metrics(baseline["with_port_groups"]["confusion_true_rows_predicted_columns"]),
        "calibration": validation, "test": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, required=True, help="New local folder for reports and fitted models")
    args = parser.parse_args()
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    args.output.mkdir(parents=True, exist_ok=False)
    features, y, later, hashes = read_full(args.archive)
    if hashes != baseline["source_sha256"] or LABELS != baseline["labels"]:
        raise ValueError("Source files or label order changed.")
    groups = pd.util.hash_pandas_object(features.drop(columns=PORTS), index=False).to_numpy()
    report = {"source_sha256": hashes, "labels": LABELS, "seed": SEED,
              "versions": {k: version(k) for k in ("numpy", "pandas", "scikit-learn", "xgboost")}}
    with threadpool_limits(limits=1, user_api="blas"):
        for key in ("chronological", "grouped"):
            print("Run", key, flush=True)
            report[key] = experiment(features, y, groups, later, key == "chronological",
                                     args.output / key, baseline[key])
            (args.output / "two-stage-results.json").write_text(
                json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
            gc.collect()


if __name__ == "__main__":
    main()
