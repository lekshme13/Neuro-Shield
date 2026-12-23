"""Inspect Kaggle's UNSW-NB15 CSV partitions without fitting a model."""

import csv
import hashlib
from collections import Counter
from pathlib import Path


def inspect(path):
    patterns = Counter()
    labels = Counter()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        header = next(rows)
        if len(header) != 45 or header[0] != "id" or header[-2:] != ["attack_cat", "label"]:
            raise ValueError(f"Unexpected columns in {path.name}")
        for row in rows:
            if len(row) != len(header) or row[-1] not in ("0", "1"):
                raise ValueError(f"Invalid row at line {rows.line_num}")
            labels[row[-1]] += 1
            # Exact CSV field contents, excluding ID and both forms of the target.
            patterns[hashlib.sha256("\x00".join(row[1:-2]).encode()).digest()] += 1
    print(path.name, sum(labels.values()), "rows,", labels["0"], "normal,", labels["1"], "attack")
    print("SHA-256", hashlib.sha256(path.read_bytes()).hexdigest())
    return header, patterns


if __name__ == "__main__":
    root = Path(__file__).resolve().parent / "data" / "unsw-nb15"
    cols_a, a = inspect(root / "UNSW_NB15_testing-set.csv")
    cols_b, b = inspect(root / "UNSW_NB15_training-set.csv")
    if cols_a != cols_b:
        raise ValueError("The files use different fields.")
    common = a.keys() & b.keys()
    print(len(common), "distinct patterns occur in both files.")
    print("Matching rows in file order", sum(a[k] for k in common), sum(b[k] for k in common))
