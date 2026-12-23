"""Evaluate Neuro Shield models and compare alert thresholds."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.decomposition import PCA
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, confusion_matrix, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


NUMERIC = [
    "network_packet_size",
    "login_attempts",
    "session_duration",
    "ip_reputation_score",
    "failed_logins",
    "unusual_time_access",
]
CATEGORICAL = ["protocol_type", "encryption_used", "browser_type"]
TARGET = "attack_detected"
SEED = 42
N_SPLITS = 5


def load_dataset(payload):
    stream = io.StringIO(payload.decode("utf-8-sig"), newline="")
    reader = csv.reader(stream, strict=True)
    headers = [name.strip() for name in next(reader, [])]
    if len(set(headers)) != len(headers):
        raise ValueError("The CSV has duplicate column names.")
    required = [*NUMERIC, *CATEGORICAL, TARGET]
    missing = sorted(set(required).difference(headers))
    if missing:
        raise ValueError(f"Missing required CSV columns: {', '.join(missing)}.")

    rows = []
    for row in reader:
        if len(row) != len(headers):
            raise ValueError(f"Incorrect field count at CSV line {reader.line_num}.")
        rows.append(row)

    # Read text directly so the literal encryption value "None" stays a category.
    data = pd.DataFrame(rows, columns=headers)
    features = data[NUMERIC + CATEGORICAL].copy()
    for name in NUMERIC:
        values = pd.to_numeric(features[name].str.strip(), errors="coerce")
        if not np.isfinite(values.to_numpy(dtype=float)).all():
            raise ValueError(f"Column {name} requires a finite number in every row.")
        features[name] = values
    for name in CATEGORICAL:
        values = features[name].str.strip()
        if values.eq("").any():
            raise ValueError(f"Column {name} requires a category in every row.")
        features[name] = values

    labels = data[TARGET].str.strip()
    if set(labels) != {"0", "1"}:
        raise ValueError("attack_detected must contain both classes and use only 0 and 1.")
    return features, labels.astype(int)


def make_pipeline(use_pca):
    preprocessing = ColumnTransformer([
        ("numbers", StandardScaler(), NUMERIC),
        ("categories", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL),
    ])
    reduction = PCA(n_components=0.95, svd_solver="full") if use_pca else "passthrough"
    return Pipeline([
        ("preprocessing", preprocessing),
        ("pca", reduction),
        ("classifier", RandomForestClassifier(n_estimators=100, random_state=SEED, n_jobs=1)),
    ])


def evaluate(model, features, labels):
    predictions = model.predict(features)
    scores = model.predict_proba(features)[:, 1]
    matrix = confusion_matrix(labels, predictions, labels=[0, 1])
    true_negatives, false_positives, false_negatives, true_positives = matrix.ravel()
    reduction = model.named_steps["pca"]
    metrics = classification_report(
        labels, predictions, labels=[0, 1], output_dict=True, zero_division=0
    )
    return {
        "features_after_encoding": len(model.named_steps["preprocessing"].get_feature_names_out()),
        "features_used_by_classifier": int(model.named_steps["classifier"].n_features_in_),
        "pca_variance_retained": float(reduction.explained_variance_ratio_.sum())
        if isinstance(reduction, PCA) else None,
        "accuracy": metrics["accuracy"],
        "macro_f1": metrics["macro avg"]["f1-score"],
        "attack_precision": metrics["1"]["precision"],
        "attack_recall": metrics["1"]["recall"],
        "roc_auc": float(roc_auc_score(labels, scores)),
        "false_positive_rate": float(false_positives / (false_positives + true_negatives)),
        "confusion_counts": {
            "true_negatives": int(true_negatives),
            "false_positives": int(false_positives),
            "false_negatives": int(false_negatives),
            "true_positives": int(true_positives),
        },
    }


def split_dataset(features, labels):
    # Identical model inputs share a group, regardless of session ID or label.
    groups = features.groupby(list(features.columns), sort=False).ngroup()
    if groups.groupby(labels).nunique().min() < N_SPLITS:
        raise ValueError(f"Each class requires at least {N_SPLITS} distinct feature rows.")
    splitter = StratifiedGroupKFold(n_splits=N_SPLITS, shuffle=True, random_state=SEED)
    train, test = next(splitter.split(features, labels, groups))
    if labels.iloc[train].nunique() != 2 or labels.iloc[test].nunique() != 2:
        raise ValueError("The grouped split did not put both classes in training and testing.")
    return train, test, groups


def run_baseline(csv_path):
    payload = csv_path.read_bytes()
    features, labels = load_dataset(payload)
    train, test, groups = split_dataset(features, labels)

    results = {}
    for name, use_pca in [("random_forest", False), ("pca_random_forest", True)]:
        model = make_pipeline(use_pca)
        model.fit(features.iloc[train], labels.iloc[train])
        results[name] = evaluate(model, features.iloc[test], labels.iloc[test])

    return {
        "dataset_file": csv_path.name,
        "dataset_sha256": hashlib.sha256(payload).hexdigest(),
        "rows": len(features),
        "train_rows": len(train),
        "test_rows": len(test),
        "unique_feature_rows": int(groups.nunique()),
        "shared_groups_between_train_and_test": len(set(groups.iloc[train]) & set(groups.iloc[test])),
        "split_seed": SEED,
        "split_folds": N_SPLITS,
        "scikit_learn_version": sklearn.__version__,
        "results": results,
    }


def compare_thresholds(csv_path):
    payload = csv_path.read_bytes()
    features, labels = load_dataset(payload)
    train, test, groups = split_dataset(features, labels)
    development_features = features.iloc[train]
    development_labels = labels.iloc[train]
    development_groups = groups.iloc[train]
    if development_groups.groupby(development_labels).nunique().min() < N_SPLITS:
        raise ValueError(f"Threshold comparison requires {N_SPLITS} distinct training rows per class.")
    splitter = StratifiedGroupKFold(n_splits=N_SPLITS, shuffle=True, random_state=SEED)
    folds = splitter.split(development_features, development_labels, development_groups)
    scores = cross_val_predict(
        make_pipeline(use_pca=False), development_features, development_labels,
        cv=folds, method="predict_proba",
    )[:, 1]

    comparisons = []
    for percent in range(5, 100, 5):
        threshold = percent / 100
        matrix = confusion_matrix(development_labels, scores >= threshold, labels=[0, 1])
        true_negatives, false_positives, false_negatives, true_positives = matrix.ravel()
        comparisons.append({
            "threshold": threshold,
            "false_alerts": int(false_positives),
            "missed_attacks": int(false_negatives),
            "attacks_flagged": int(true_positives),
            "attack_recall": float(true_positives / (true_positives + false_negatives)),
            "false_positive_rate": float(false_positives / (false_positives + true_negatives)),
        })

    return {
        "dataset_file": csv_path.name,
        "dataset_sha256": hashlib.sha256(payload).hexdigest(),
        "model": "random_forest",
        "alert_rule": "score >= threshold",
        "validation_rows": len(train),
        "validation_normal_rows": int(development_labels.eq(0).sum()),
        "validation_attack_rows": int(development_labels.eq(1).sum()),
        "step_1_test_rows_excluded": len(test),
        "validation_folds": N_SPLITS,
        "split_seed": SEED,
        "scikit_learn_version": sklearn.__version__,
        "thresholds": comparisons,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="Path to the labeled thesis-schema CSV")
    parser.add_argument("--report", type=Path, help="Write a new JSON report at this path")
    parser.add_argument(
        "--compare-thresholds", action="store_true",
        help="Compare alert thresholds on the development records",
    )
    args = parser.parse_args()
    try:
        run = compare_thresholds if args.compare_thresholds else run_baseline
        report = json.dumps(run(args.csv), indent=2, allow_nan=False) + "\n"
        if args.report:
            with args.report.open("x", encoding="utf-8", newline="\n") as output:
                output.write(report)
    except FileExistsError:
        parser.exit(2, "Error: report already exists. Choose a new report path.\n")
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(2, f"Error: {error}\n")
    print(report, end="")


if __name__ == "__main__":
    main()
