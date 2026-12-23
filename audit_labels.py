"""Empirical ten-class accuracy ceiling for identical feature vectors."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from benchmark_unsw import FILES, grouped_split, load_flows


def ceiling(counts):
    rows = sum(sum(c.values()) for c in counts.values())
    if not rows:
        raise ValueError("Empty partition")
    correct = sum(max(c.values()) for c in counts.values())
    return {
        "rows": rows,
        "patterns": len(counts),
        "conflicting_patterns": sum(len(c) > 1 for c in counts.values()),
        "minimum_errors": rows - correct,
        "maximum_correct": correct,
        "maximum_accuracy": correct / rows,
    }


def audit(folder):
    features, labels = load_flows(folder)
    _, partitions = grouped_split(features)
    # Compare complete tuples directly. Do not rely on hash equality to prove conflicts.
    counts = defaultdict(Counter)
    for row, label in zip(features.itertuples(index=False, name=None), labels, strict=True):
        counts[row][label] += 1
    full = ceiling(counts)
    counts.clear()
    # Second pass uses the original CSV text, before numeric conversions.
    is_test = np.zeros(len(features), dtype=bool)
    is_test[partitions["test"]] = True
    test = defaultdict(Counter)
    index = 0
    for name in FILES:
        with (folder / name).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            header = next(reader)
            if header[1:-2] != list(features) or header[-2:] != ["attack_cat", "label"]:
                raise ValueError("Unexpected column order")
            for row in reader:
                if row[-2].strip() != labels[index]:
                    raise ValueError("Unexpected row order")
                key = tuple(row[1:-2])
                counts[key][labels[index]] += 1
                if is_test[index]:
                    test[key][labels[index]] += 1
                index += 1
    if index != len(features):
        raise ValueError("Missing records")
    return {"model_inputs": full, "raw_fields": ceiling(counts), "test_raw_fields": ceiling(test)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/unsw-nb15"))
    args = parser.parse_args()
    print(json.dumps(audit(args.data), indent=2))
