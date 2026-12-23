"""Ten-way UNSW-NB15 study on the original four flow files, separate from the 42-field split."""

import argparse
import gc
import hashlib
import json
from importlib.metadata import version
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, f1_score
from threadpoolctl import threadpool_limits

from benchmark_unsw import NORMAL, SEED, build_encoder
from research_unsw import estimator

LABELS = [NORMAL, "Analysis", "Backdoor", "DoS", "Exploits", "Fuzzers", "Generic",
          "Reconnaissance", "Shellcode", "Worms"]
PORTS = ["sport_group", "dsport_group"]
# Exclude IPs, TCP sequence numbers, last timestamp, and all identifiers.
# Start time is used only to separate the two capture periods.
SKIP = {0, 2, 20, 21, 29}
TEXT = {1, 3, 4, 5, 13, 37, 38, 39, 47}
NAMES = {4: "proto", 5: "state", 13: "service"}
CAP = 300000


def port_group(text):
    """Represent a low service port exactly and group high ports by range."""
    numeric = pd.to_numeric(text, errors="coerce").astype(float)
    hex_rows = text.str.fullmatch(r"0x[0-9a-fA-F]+")
    if hex_rows.any():
        numeric.loc[hex_rows] = text[hex_rows].map(lambda s: int(s, 16)).astype(float)
    numeric = numeric.where(numeric.between(0, 65535), -1)
    return np.select([numeric < 1024, numeric < 49152], [numeric, 1024], default=49152).astype(np.float32)


def normalize_labels(category, binary):
    clean = category.str.strip().replace({"Backdoors": "Backdoor", "": NORMAL})
    if not clean.isin(LABELS).all():
        raise ValueError("Unknown attack category.")
    codes = pd.Categorical(clean, categories=LABELS).codes
    if (codes < 0).any() or not np.array_equal((codes > 0).astype(int), np.asarray(binary)):
        raise ValueError("Unknown category or inconsistent binary label.")
    return codes


def prepare_inputs(df):
    """Apply the same transformations to a fresh frame at training and prediction."""
    for j in (37, 38, 39):
        df[j] = pd.to_numeric(df[j].str.strip().replace("", "0")).astype(np.float32)
    for j, name in zip((1, 3), PORTS):
        df[name] = port_group(df.pop(j))
    for j in NAMES:
        df[j] = df[j].str.strip()
    df.columns = [j if j in PORTS else NAMES.get(j, f"field_{j+1}") for j in df]
    return df


def read_full(path):
    frames, targets, periods, hashes = [], [], [], {}
    previous = None
    with ZipFile(path) as archive:
        for i in range(1, 5):
            filename = f"UNSW-NB15_{i}.csv"
            info = archive.getinfo(filename)
            if info.file_size > 200_000_000:
                raise ValueError("Unexpected CSV size")
            digest = hashlib.sha256()
            with archive.open(filename) as stream:
                first = stream.readline()
                if previous is not None and previous != first.decode("utf-8-sig").strip():
                    raise ValueError("Unexpected file boundary. Check the Kaggle version.")
                digest.update(first)
                for data in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(data)
                    previous = data.splitlines()[-1].decode("utf8").strip()
                hashes[filename] = digest.hexdigest()
            selected = [j for j in range(49) if j not in SKIP]
            dtypes = {j: str if j in TEXT else (np.int64 if j == 28 else np.float32) for j in selected}
            with archive.open(filename) as stream:
                for df in pd.read_csv(stream, header=None, encoding="utf-8-sig", keep_default_na=False,
                                      skiprows=int(i > 1), usecols=selected, dtype=dtypes, chunksize=100000):
                    targets.append(normalize_labels(df.pop(47), df.pop(48)))
                    # February 1, 2015 UTC is between the two collection periods.
                    periods.append(df.pop(28).to_numpy() >= 1422748800)
                    frames.append(prepare_inputs(df))
            print("Loaded", filename, flush=True)
    features, y, later = pd.concat(frames, ignore_index=True), np.concatenate(targets), np.concatenate(periods)
    if len(y) != 2540044 or np.unique(y).size != len(LABELS):
        raise ValueError("Unexpected full dataset")
    return features, y, later, hashes


def summary(y, predicted):
    cm = confusion_matrix(y, predicted, labels=np.arange(len(LABELS)))
    tn = int(cm[0, 0])
    normal = int(cm[0].sum())
    attacks = len(y) - normal
    return {
        "rows": len(y), "correct": int(cm.trace()), "accuracy": float(cm.trace() / len(y)),
        "always_normal_accuracy": normal / len(y),
        "macro_f1": float(f1_score(y, predicted, labels=np.arange(len(LABELS)), average="macro", zero_division=0)),
        "balanced_accuracy": float((cm.diagonal() / cm.sum(axis=1)).mean()),
        "false_alerts": normal - tn, "false_per_1000_normal": 1000 * (normal - tn) / normal,
        "missed_attacks": int(cm[1:, 0].sum()),
        "correct_attack_type_fraction": float((cm.trace() - tn) / attacks),
        "by_class": {name: {"rows": int(cm[j].sum()), "correct": int(cm[j,j])}
                     for j, name in enumerate(LABELS)},
        "confusion_true_rows_predicted_columns": cm.tolist(),
    }


def split_indices(groups, later, temporal):
    if temporal:
        test = np.flatnonzero(later)
        pool = np.flatnonzero(~later & ~np.isin(groups, np.unique(groups[test])))
    else:
        # Partition by a hash of the shared inputs, so port variants stay together.
        test_mask = groups % 5 == 0
        test, pool = np.flatnonzero(test_mask), np.flatnonzero(~test_mask)
    rng = np.random.default_rng(SEED)
    train = np.sort(rng.choice(pool, min(CAP, len(pool)), replace=False))
    if np.intersect1d(groups[train], groups[test]).size:
        raise ValueError("Shared feature group")
    return train, test, len(pool)


def experiment(features, y, later, temporal):
    common = features.drop(columns=PORTS)
    groups = pd.util.hash_pandas_object(common, index=False).to_numpy()
    train, test, pool = split_indices(groups, later, temporal)
    if not all(np.unique(y[rows]).size == len(LABELS) for rows in (train, test)):
        raise ValueError("Missing class")
    result = {"eligible_training_rows": pool, "training_rows": len(train), "test_rows": len(test),
              "training_counts": np.bincount(y[train]).tolist(), "shared_groups": 0}
    for key, frame in (("without_ports", common), ("with_port_groups", features)):
        print("Training", "chronological" if temporal else "grouped", key, flush=True)
        encoder = build_encoder()
        x = encoder.fit_transform(frame.iloc[train])
        model = estimator("XGBoost")
        model.fit(x, y[train])
        del x
        predictions = []
        for start in range(0, len(test), 40000):
            rows = test[start:start + 40000]
            predictions.append(model.predict(encoder.transform(frame.iloc[rows])).astype(np.int8))
        result[key] = summary(y[test], np.concatenate(predictions))
        print(key, result[key]["accuracy"], result[key]["macro_f1"], flush=True)
        del model
        gc.collect()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Kaggle mrwellsdavid/unsw-nb15 ZIP")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        parser.error("Use a new report path")
    features, y, later, hashes = read_full(args.archive)
    report = {"source_sha256": hashes, "rows": len(y), "labels": LABELS, "seed": SEED,
              "class_counts": np.bincount(y).tolist(), "xgboost": version("xgboost")}
    with threadpool_limits(limits=1, user_api="blas"):
        for key in ("grouped", "chronological"):
            report[key] = experiment(features, y, later, key == "chronological")
    with args.report.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
