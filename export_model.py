"""Export the Random Forest and its preprocessing as a checked ONNX model."""

import argparse
import hashlib
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
from sklearn.pipeline import Pipeline
from skl2onnx import convert_sklearn
from skl2onnx.common.data_types import DoubleTensorType, StringTensorType
from skl2onnx.sklapi import CastTransformer

from train import CATEGORICAL, NUMERIC, load_dataset, make_pipeline, split_dataset


FOREST_VARIANTS = {
    "baseline": {},
    "compact": {"classifier__n_estimators": 40, "classifier__min_samples_leaf": 2},
}
APP_CHECK_CUTOFFS = (0.40, 0.55, 0.65)


def make_forest(variant):
    return make_pipeline(use_pca=False).set_params(**FOREST_VARIANTS[variant])


def serialize_onnx(model, example, dataset_sha256):
    preprocessing = model.named_steps["preprocessing"]
    classifier = model.named_steps["classifier"]
    # The scikit-learn trees compare float32 inputs after float64 scaling.
    cast = CastTransformer(dtype=np.float32).fit(preprocessing.transform(example))
    pipeline = Pipeline([
        ("preprocessing", preprocessing), ("cast", cast), ("classifier", classifier),
    ])
    graph = convert_sklearn(
        pipeline,
        name="Neuro Shield Random Forest",
        initial_types=[(name, DoubleTensorType([None, 1])) for name in NUMERIC]
        + [(name, StringTensorType([None, 1])) for name in CATEGORICAL],
        options={
            id(preprocessing.named_transformers_["numbers"]): {"div": "div"},
            id(classifier): {"zipmap": False},
        },
        target_opset=17,
    )
    onnx.helper.set_model_props(graph, {"training_csv_sha256": dataset_sha256})
    onnx.checker.check_model(graph)
    return graph.SerializeToString()


def verify_onnx_scores(model, artifact, checked):
    inputs = {name: checked[name].to_numpy(dtype=np.float64).reshape(-1, 1) for name in NUMERIC}
    inputs.update({name: checked[name].to_numpy(dtype=object).reshape(-1, 1) for name in CATEGORICAL})
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    session = ort.InferenceSession(artifact, sess_options=options, providers=["CPUExecutionProvider"])
    probabilities = session.run(["probabilities"], inputs)[0][:, 1].astype(float)
    expected = model.predict_proba(checked)[:, 1]
    max_difference = float(np.max(np.abs(probabilities - expected)))
    if not np.isfinite(max_difference) or max_difference > 1e-6:
        raise ValueError(f"ONNX scores differ from Python scores by up to {max_difference:.8g}.")

    # Round scores before comparing so equivalent scores on the cutoff produce the same flag.
    app_scores = np.round(probabilities, 4)
    python_scores = np.round(expected, 4)
    for cutoff in APP_CHECK_CUTOFFS:
        if not np.array_equal(app_scores >= cutoff, python_scores >= cutoff):
            raise ValueError(f"ONNX and Python disagree on flags at the {cutoff:.2f} cutoff.")
    return max_difference


def export_model(csv_path, output_path, variant="baseline"):
    payload = csv_path.read_bytes()
    features, labels = load_dataset(payload)
    train, test, _ = split_dataset(features, labels)
    model = make_forest(variant)
    model.fit(features.iloc[train], labels.iloc[train])
    artifact = serialize_onnx(model, features.iloc[train[:1]], hashlib.sha256(payload).hexdigest())
    checked = features.iloc[test]
    max_difference = verify_onnx_scores(model, artifact, checked)

    with output_path.open("xb") as output:
        output.write(artifact)
    return len(checked), max_difference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="Path to the labeled thesis-schema CSV")
    parser.add_argument("--output", type=Path, required=True, help="Path for the new ONNX file")
    parser.add_argument("--variant", choices=FOREST_VARIANTS, default="baseline")
    args = parser.parse_args()
    try:
        checked_rows, max_difference = export_model(args.csv, args.output, args.variant)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Error: {error}\n")
    print(f"Checked {checked_rows:,} rows. Maximum score difference: {max_difference:.8g}.")
    print(f"Saved {args.output}.")


if __name__ == "__main__":
    main()
