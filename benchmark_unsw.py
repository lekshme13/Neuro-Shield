"""Compare binary and ten-class Random Forests on a custom grouped UNSW-NB15 split."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder


FILES = {
    "UNSW_NB15_testing-set.csv": "bec7dd5ec88dc2a0ccc7a07879d338395ed7421750f675fd0339e07dfe0648fa",
    "UNSW_NB15_training-set.csv": "734fe6642edf758f7c94d7d9149426b49d202fe8e7bf0bef47392489c3c0a559",
}
CATEGORIES = ["proto", "service", "state"]
NORMAL = "Normal"
SEED = 42
FOREST = dict(n_estimators=64, max_depth=18, min_samples_leaf=2, random_state=SEED, n_jobs=2)


def load_flows(folder):
    frames = []
    for name, expected in FILES.items():
        path = folder / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unexpected file content for {name}. See docs/unsw-nb15.md.")
        frames.append(pd.read_csv(path, keep_default_na=False))
    data = pd.concat(frames, ignore_index=True)
    types = data["attack_cat"].str.strip().to_numpy(dtype=str)
    labels = data["label"].to_numpy()
    if not np.array_equal(labels, (types != NORMAL).astype(int)):
        raise ValueError("Binary labels and attack categories disagree.")
    features = data.drop(columns=["id", "attack_cat", "label"])
    # Match the precision used by the forest before grouping identical rows.
    for name in features:
        if name in CATEGORIES:
            features[name] = features[name].str.strip()
        else:
            column = features[name].to_numpy(dtype=np.float32)
            if not np.isfinite(column).all():
                raise ValueError(f"Non-finite values in {name}")
            features[name] = np.where(column == 0, np.float32(0), column)
    return features, types


def grouped_split(features):
    # The ID, file of origin and labels play no role in assigning rows.
    groups = pd.util.hash_pandas_object(features, index=False).to_numpy()
    dev, test = train_test_split(np.unique(groups), test_size=0.2, random_state=SEED)
    train, valid = train_test_split(dev, test_size=0.25, random_state=SEED + 1)
    parts = {
        name: np.flatnonzero(np.isin(groups, keys))
        for name, keys in (("train", train), ("validation", valid), ("test", test))
    }
    return groups, parts


def build_encoder():
    return ColumnTransformer(
        [("categories", OneHotEncoder(handle_unknown="ignore", dtype=np.float32), CATEGORIES)],
        remainder="passthrough",
        sparse_threshold=0,
    )


def build_forest():
    return make_pipeline(build_encoder(), RandomForestClassifier(**FOREST))


def predict(model, features, multiclass):
    probabilities = model.predict_proba(features)
    if multiclass:
        attacks = model.classes_ != NORMAL
        attack_probs = probabilities[:, attacks]
        scores = attack_probs.sum(axis=1)
        names = model.classes_[attacks][attack_probs.argmax(axis=1)]
    else:
        scores = probabilities[:, model.classes_ == 1].ravel()
        names = None
    # Use integer score units to keep tied scores together at the decision boundary.
    return np.floor(np.clip(scores, 0, 1) * 10000 + 0.5).astype(int), names


def choose_cutoff(normal_scores, per_thousand):
    if not 0 <= per_thousand < 1000 or len(normal_scores) == 0:
        raise ValueError("A valid false-alert budget and normal validation records are required.")
    allowed = len(normal_scores) * per_thousand // 1000
    # One unit above the first disallowed normal score is the lowest safe cutoff.
    # 10001 means even a score of 1.0000 would exceed the budget.
    return int(np.sort(normal_scores)[-allowed - 1]) + 1


def metrics(types, scores, names, cutoff):
    attack = types != NORMAL
    flags = scores >= cutoff
    hits = int((flags & attack).sum())
    false = int((flags & ~attack).sum())
    report = {
        "false_alerts": false,
        "false_alerts_per_1000_normal": 1000 * false / int((~attack).sum()),
        "detected_attacks": hits,
        "missed_attacks": int(attack.sum()) - hits,
        "recall": hits / int(attack.sum()),
        "precision": hits / (hits + false) if hits + false else None,
        "by_attack": {},
    }
    for kind in sorted(set(types[attack])):
        mask = types == kind
        entry = {"rows": int(mask.sum()), "detected": int((flags & mask).sum())}
        if names is not None:
            entry["correct_type_and_flag"] = int((mask & flags & (names == kind)).sum())
        report["by_attack"][kind] = entry
    if names is not None:
        predictions = np.where(flags, names, NORMAL)
        correct = int((attack & (types == predictions)).sum())
        report["correct_type_and_flag"] = correct
        report["correct_type_fraction_of_all_attacks"] = correct / int(attack.sum())
        report["ten_class_macro_f1"] = float(f1_score(types, predictions, average="macro", zero_division=0))
    return report


def compare(features, types, per_thousand=5):
    groups, parts = grouped_split(features)
    attack = types != NORMAL
    labels_per_group = pd.Series(attack).groupby(groups).nunique()
    report = {
        "split": "custom 60/20/20 by unique input group",
        "seeds": [SEED, SEED + 1],
        "feature_names": list(features),
        "unique_groups": len(labels_per_group),
        "groups_with_both_binary_labels": int((labels_per_group > 1).sum()),
        "forest": FOREST,
        "validation_false_alert_limit_per_1000_normal": per_thousand,
        "partitions": {},
        "models": {},
    }
    for name, indices in parts.items():
        if set(types[indices]) != set(types):
            raise ValueError(f"Missing classes in {name} partition.")
        report["partitions"][name] = {
            "groups": len(np.unique(groups[indices])),
            "rows": len(indices),
            "normal": int((~attack[indices]).sum()),
            "attack": int(attack[indices].sum()),
        }
    if sum(p["groups"] for p in report["partitions"].values()) != len(labels_per_group):
        raise ValueError("Input groups overlap between partitions.")

    train, valid, test = (parts[name] for name in ("train", "validation", "test"))
    for name, multiclass in (("binary", False), ("multiclass", True)):
        model = build_forest()
        target = types if multiclass else attack.astype(int)
        model.fit(features.iloc[train], target[train])
        scores, names = predict(model, features.iloc[valid], multiclass)
        cutoff = choose_cutoff(scores[~attack[valid]], per_thousand)
        result = {
            "cutoff": cutoff / 10000 if cutoff <= 10000 else None,
            "validation": metrics(types[valid], scores, names, cutoff),
        }
        scores, names = predict(model, features.iloc[test], multiclass)
        result["test"] = metrics(types[test], scores, names, cutoff)
        report["models"][name] = result
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/unsw-nb15"))
    parser.add_argument("--report", type=Path, help="Write a new JSON report")
    args = parser.parse_args()
    try:
        features, types = load_flows(args.data)
        report = compare(features, types)
        report["sha256"] = FILES
        report["versions"] = {"sklearn": sklearn.__version__, "pandas": pd.__version__, "numpy": np.__version__}
        output = json.dumps(report, indent=2, allow_nan=False) + "\n"
        if args.report:
            with args.report.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(output)
        print(output, end="")
    except (OSError, ValueError) as error:
        parser.exit(2, f"Error: {error}\n")


if __name__ == "__main__":
    main()
