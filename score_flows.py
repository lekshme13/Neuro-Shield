"""Run the local two-stage models on a headerless UNSW-NB15 flow sample."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd

from benchmark_full import LABELS, NAMES, SKIP, TEXT, prepare_inputs
from benchmark_unsw import CATEGORIES, build_encoder
from research_unsw import estimator
from two_stage import METHODS, RULES, detector_scores, route


def read_sample(path):
    if path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("Choose a sample no larger than 2 MiB.")
    records = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for number, row in enumerate(csv.reader(stream, strict=True), 1):
            if len(row) not in (47, 49):
                raise ValueError(f"Record {number} needs the original 47 or 49 fields in UNSW order.")
            if number > 5000:
                raise ValueError("Choose at most 5,000 records.")
            # Omit source labels, addresses, times and TCP sequence numbers.
            records.append({j: row[j] for j in range(47) if j not in SKIP and j != 28})
    if not records:
        raise ValueError("Empty sample.")
    df = pd.DataFrame(records, dtype=str)
    for j in df:
        if j not in TEXT:
            df[j] = pd.to_numeric(df[j]).astype(np.float32)
    for j in NAMES:
        if df[j].str.strip().eq("").any():
            raise ValueError("Empty protocol, state or service.")
    inputs = prepare_inputs(df)
    if not np.isfinite(inputs.drop(columns=CATEGORIES).to_numpy()).all():
        raise ValueError("Non-finite numeric value.")
    return inputs


def encode(inputs, schema):
    if (list(inputs) != schema["fields"] or schema["categorical"] != CATEGORIES
            or schema["labels"] != LABELS):
        raise ValueError("The model schema does not match the flow inputs.")
    encoder = build_encoder().set_params(categories__categories=schema["levels"])
    # Categories are fixed by the saved training vocabulary, including unknown handling.
    return encoder.fit_transform(inputs)


def score(folder, inputs, method, rule):
    if method not in METHODS or rule not in RULES:
        raise ValueError("Unknown model or cutoff rule.")
    schema = json.loads((folder / "schema.json").read_text(encoding="utf-8"))
    x = encode(inputs, schema)
    cutoff = schema["cutoffs_x10000"][rule]
    if not isinstance(cutoff, int) or not 0 <= cutoff <= 10000:
        raise ValueError("No usable cutoff for this rule.")
    detector = estimator("XGBoost")
    detector.load_model(folder / "detector.ubj")
    classifier = estimator("XGBoost")
    classifier.load_model(folder / (method + ".ubj"))
    scores = detector_scores(detector, x)
    predictions = route(classifier, x, scores, cutoff)
    return [(i, f"{value / 10000:.4f}", f"{cutoff / 10000:.4f}", LABELS[k])
            for i, (value, k) in enumerate(zip(scores, predictions), 1)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Trusted model folder containing schema.json")
    parser.add_argument("sample", type=Path)
    parser.add_argument("--method", choices=METHODS, required=True)
    parser.add_argument("--rule", choices=RULES, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        rows = score(args.folder, read_sample(args.sample), args.method, args.rule)
        with args.output.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["record", "detector_score", "cutoff", "prediction"])
            writer.writerows(rows)
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
    print(f"Scored {len(rows)} flows. Wrote {args.output}.")


if __name__ == "__main__":
    main()
