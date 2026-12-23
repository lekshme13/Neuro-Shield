"""Compare model size and missed attacks under the same false-alert limit."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.metrics import roc_curve
from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict

from export_model import FOREST_VARIANTS, make_forest, serialize_onnx, verify_onnx_scores
from train import N_SPLITS, SEED, load_dataset, split_dataset


def choose_cutoff(labels, scores, false_alert_limit):
    false_alert_rates, _, cutoffs = roc_curve(labels, scores, drop_intermediate=False)
    cutoff = float(cutoffs[false_alert_rates <= false_alert_limit][-1])
    return cutoff if np.isfinite(cutoff) else None


def alert_counts(labels, scores, cutoff):
    flags = scores >= cutoff if cutoff is not None else np.zeros(len(scores), dtype=bool)
    attacks = np.asarray(labels) == 1
    false_alerts = int((flags & ~attacks).sum())
    missed_attacks = int((~flags & attacks).sum())
    return {
        "false_alerts": false_alerts,
        "false_alert_rate": false_alerts / int((~attacks).sum()),
        "missed_attacks": missed_attacks,
        "attack_recall": 1 - missed_attacks / int(attacks.sum()),
    }


def check_external_overlap(reference, external):
    reference_rows = pd.MultiIndex.from_frame(reference)
    external_rows = pd.MultiIndex.from_frame(external)
    if external_rows.isin(reference_rows).any():
        raise ValueError("The external CSV shares feature rows with the project dataset.")


def benchmark(csv_path, false_alert_limit=0.005, external_csv=None):
    if not 0 <= false_alert_limit < 1:
        raise ValueError("The false-alert limit must be at least 0 and less than 1.")
    payload = csv_path.read_bytes()
    dataset_sha256 = hashlib.sha256(payload).hexdigest()
    features, labels = load_dataset(payload)
    train, test, groups = split_dataset(features, labels)
    dev_features = features.iloc[train]
    dev_labels = labels.iloc[train]
    dev_groups = groups.iloc[train]
    if dev_groups.groupby(dev_labels).nunique().min() < N_SPLITS:
        raise ValueError(f"Benchmarking requires {N_SPLITS} distinct development rows per class.")
    splitter = StratifiedGroupKFold(n_splits=N_SPLITS, shuffle=True, random_state=SEED)
    folds = list(splitter.split(dev_features, dev_labels, dev_groups))
    if any(dev_labels.iloc[fit].nunique() != 2 for fit, _ in folds):
        raise ValueError("Every training fold must contain both classes.")

    report = {
        "dataset_file": csv_path.name,
        "dataset_sha256": dataset_sha256,
        "validation_folds": N_SPLITS,
        "split_seed": SEED,
        "validation_normal_rows": int(dev_labels.eq(0).sum()),
        "validation_attack_rows": int(dev_labels.eq(1).sum()),
        "validation_false_alert_limit": false_alert_limit,
        "export_check_rows": len(test),
        "scikit_learn_version": sklearn.__version__,
        "models": {},
    }
    if external_csv is not None:
        external_payload = external_csv.read_bytes()
        external_features, external_labels = load_dataset(external_payload)
        check_external_overlap(features, external_features)
        report["external_dataset"] = {
            "file": external_csv.name,
            "sha256": hashlib.sha256(external_payload).hexdigest(),
            "normal_rows": int(external_labels.eq(0).sum()),
            "attack_rows": int(external_labels.eq(1).sum()),
        }

    for variant in FOREST_VARIANTS:
        model = make_forest(variant)
        scores = cross_val_predict(model, dev_features, dev_labels, cv=folds, method="predict_proba")[:, 1]
        cutoff = choose_cutoff(dev_labels, scores, false_alert_limit)
        model.fit(dev_features, dev_labels)
        artifact = serialize_onnx(model, dev_features.iloc[:1], dataset_sha256)
        difference = verify_onnx_scores(model, artifact, features.iloc[test])
        classifier = model.named_steps["classifier"]
        result = {
            "trees": classifier.n_estimators,
            "minimum_leaf_size": classifier.min_samples_leaf,
            "onnx_bytes": len(artifact),
            "export_max_score_difference": difference,
            "validation_cutoff": cutoff,
            "validation": alert_counts(dev_labels, scores, cutoff),
        }
        if external_csv is not None:
            external_scores = model.predict_proba(external_features)[:, 1]
            result["external_test"] = alert_counts(external_labels, external_scores, cutoff)
        report["models"][variant] = result

    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="Labeled project CSV")
    parser.add_argument("--external-csv", type=Path, help="Independent labeled CSV with the same features")
    parser.add_argument("--max-false-alert-rate", type=float, default=0.005)
    parser.add_argument("--report", type=Path, help="Write a new JSON report")
    args = parser.parse_args()
    try:
        report = benchmark(args.csv, args.max_false_alert_rate, args.external_csv)
        output = json.dumps(report, indent=2, allow_nan=False) + "\n"
        if args.report is not None:
            with args.report.open("x", encoding="utf-8", newline="\n") as file:
                file.write(output)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(2, f"Error: {error}\n")
    print(output, end="")


if __name__ == "__main__":
    main()
