"""Reproduce the Android explanation test fixture with the bundled ONNX model."""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import onnxruntime as ort

from train import CATEGORICAL, NUMERIC, load_dataset, split_dataset


ROOT = Path(__file__).resolve().parent
FIELDS = NUMERIC + CATEGORICAL
FIXTURE = ROOT / "app/test/fixtures/demo_explanations.json"


def normal_reference(payload):
    expected = json.loads((ROOT / "baseline.json").read_text())["dataset_sha256"]
    if hashlib.sha256(payload).hexdigest() != expected:
        raise ValueError("Expected the original training CSV matching baseline.json.")
    features, labels = load_dataset(payload)
    train, _, _ = split_dataset(features, labels)
    normal = features.iloc[train].loc[labels.iloc[train].eq(0)]
    return {
        **normal[NUMERIC].median().to_dict(),
        **normal[CATEGORICAL].mode().iloc[0].to_dict(),
    }


def explain(session, reference, row):
    n = len(FIELDS)
    inputs = {}
    for i, name in enumerate(FIELDS):
        dtype = np.float64 if name in NUMERIC else object
        values = [row[name] if mask & (1 << i) else reference[name] for mask in range(1 << n)]
        inputs[name] = np.asarray(values, dtype=dtype).reshape(-1, 1)
    scores = session.run(["probabilities"], inputs)[0][:, 1].astype(float)
    units = np.floor(np.clip(scores, 0, 1) * 10000 + 0.5).astype(int).tolist()
    changes = {}
    for i, name in enumerate(FIELDS):
        bit = 1 << i
        changes[name] = math.fsum(
            (units[mask | bit] - units[mask]) / (n * math.comb(n - 1, mask.bit_count()))
            for mask in range(1 << n) if not mask & bit
        ) / 10000
    if not math.isclose(sum(changes.values()), (units[-1] - units[0]) / 10000, abs_tol=1e-10):
        raise ValueError("Contributions do not reconstruct the score.")
    return {"scores_x10000": units, "changes": changes}


def demo_fixture(reference):
    model = (ROOT / "neuro-shield.onnx").read_bytes()
    session = ort.InferenceSession(model, providers=["CPUExecutionProvider"])
    with (ROOT / "app/assets/demo.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    return {
        "model_sha256": hashlib.sha256(model).hexdigest(),
        "reference": reference,
        "records": {str(i): explain(session, reference, rows[i - 1]) for i in (2, 4)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("training_csv", type=Path)
    parser.add_argument("--write-fixture", action="store_true")
    args = parser.parse_args()
    fixture = demo_fixture(normal_reference(args.training_csv.read_bytes()))
    if args.write_fixture:
        FIXTURE.parent.mkdir(exist_ok=True)
        FIXTURE.write_text(json.dumps(fixture) + "\n", encoding="utf-8")
    elif json.loads(FIXTURE.read_text()) != fixture:
        raise ValueError("Demo scores, comparisons or reference changed.")
    for record, result in fixture["records"].items():
        print("Record", record, result["changes"])


if __name__ == "__main__":
    main()
