import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

from benchmark_unsw import CATEGORIES, build_encoder
from plot_two_stage import render
from score_flows import encode, read_sample
from two_stage import (BUDGETS, FIXED, LABELS, METHODS, RULES, class_metrics, detector_scores,
                       expanded_attacks, measure, partition, route)


class TwoStageTests(unittest.TestCase):
    def test_only_flagged_rows_reach_specialist_in_original_order(self):
        classifier = Mock()
        x = np.arange(8).reshape(4, 2)
        classifier.predict.return_value = np.array([8, 0])
        out = route(classifier, x, np.array([4999, 5000, 0, 9999]), 5000)
        np.testing.assert_array_equal(out, [0, 9, 0, 1])
        np.testing.assert_array_equal(classifier.predict.call_args.args[0], x[[1, 3]])
        classifier.reset_mock()
        np.testing.assert_array_equal(route(classifier, x, np.zeros(4), 1), np.zeros(4))
        classifier.predict.assert_not_called()
        classifier.predict.return_value = np.array([9])
        with self.assertRaises(ValueError):
            route(classifier, x[:1], np.array([5000]), 5000)

    def test_rejects_invalid_scores_and_rounds_before_routing(self):
        model = Mock()
        model.predict_proba.return_value = np.array([[.50001, .49999], [.5001, .4999]])
        np.testing.assert_array_equal(detector_scores(model, None), [5000, 4999])
        model.predict_proba.return_value = np.array([[0, np.nan]])
        with self.assertRaises(ValueError):
            detector_scores(model, None)

    def test_attack_gate_and_exact_type_are_different(self):
        truth = np.array([*range(10), 0, 1, 2])
        preds = np.array([*range(10), 2, 0, 3])
        m = measure(truth, preds)
        self.assertEqual(m["accuracy"], 10 / 13)
        self.assertEqual(m["false_per_1000_normal"], 500)
        self.assertEqual(m["missed_attacks"], 1)
        self.assertAlmostEqual(m["attack_detection"], 10 / 11)
        self.assertAlmostEqual(m["correct_type_fraction"], 9 / 11)
        self.assertAlmostEqual(m["mean_attack_recall"], 8 / 9)
        self.assertAlmostEqual(m["by_class"]["Backdoor"]["f1"], 0.5)

    def test_extra_and_calibration_never_reuse_a_group(self):
        groups = np.repeat(np.arange(24), 2)
        with patch("two_stage.split_indices", return_value=(np.array([0]), np.array([2]), 46)):
            parts = partition(groups, None, False)
        for i, rows in enumerate(parts):
            self.assertGreater(len(rows), 0)
            for other in parts[i+1:]:
                self.assertFalse(set(groups[rows]) & set(groups[other]))
        self.assertEqual(sum(map(len, parts)), len(groups) - 2)

    def test_expanded_pool_only_uses_eligible_attack_rows(self):
        y = np.tile(np.arange(10), 4)
        selected = expanded_attacks(y, np.arange(10), np.arange(10, 30), cap=2)
        np.testing.assert_array_equal(np.bincount(y[selected]), [0] + [2] * 9)
        self.assertEqual(len(set(selected)), 18)
        self.assertTrue(np.all(selected < 30))

    def test_flow_reader_ignores_truth_and_fixed_vocabulary_matches_training(self):
        row = ["1"] * 47
        row[4], row[5], row[13], row[37] = "tcp", "FIN", "-", " "
        other = row.copy()
        other[4] = "udp"
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "sample.csv"
            with source.open("w", newline="") as f:
                csv.writer(f).writerows([row, row + ["Worms", "1"], other])
            frame = read_sample(source)
            for bad in ["", "1,2", ",".join(["inf"] * 47)]:
                source.write_text(bad)
                with self.assertRaises(ValueError):
                    read_sample(source)
        self.assertEqual(frame.shape, (3, 41))
        pd.testing.assert_series_equal(frame.iloc[0], frame.iloc[1], check_names=False)
        encoder = build_encoder().fit(frame.iloc[:2])
        levels = encoder.named_transformers_["categories"].categories_
        schema = {"fields": list(frame), "categorical": CATEGORIES,
                  "labels": LABELS, "levels": [v.tolist() for v in levels]}
        np.testing.assert_array_equal(encode(frame.iloc[2:], schema), encoder.transform(frame.iloc[2:]))
        with self.assertRaises(ValueError):
            encode(frame, {**schema, "labels": LABELS[::-1]})

    def test_report_matches_baseline_counts_matrices_and_calibration_budgets(self):
        root = Path(__file__).resolve().parents[1]
        d = json.loads((root / "two-stage-results.json").read_text(encoding="utf-8"))
        base = json.loads((root / "full-results.json").read_text(encoding="utf-8"))
        self.assertEqual(d["labels"], LABELS)
        self.assertEqual(d["source_sha256"], base["source_sha256"])
        self.assertEqual(render(d), (root / "docs/two-stage.svg").read_text(encoding="utf-8"))
        matrix = "confusion_true_rows_predicted_columns"
        for key in ("chronological", "grouped"):
            p = d[key]
            self.assertEqual(p["detector_counts"], base[key]["training_counts"])
            self.assertEqual(p["baseline"], class_metrics(base[key]["with_port_groups"][matrix]))
            self.assertEqual(p["test_counts"], np.sum(p["baseline"][matrix], axis=1).tolist())
            for rule, cutoff in FIXED.items():
                self.assertEqual(p["cutoffs_x10000"][rule], cutoff)
            for method in METHODS:
                for budget in BUDGETS:
                    m = p["calibration"][method][f"limit_{budget}"]
                    self.assertLessEqual(m["false_per_1000_normal"], budget)
                for kind in ("calibration", "test"):
                    self.assertEqual(set(p[kind][method]), set(RULES))
                    for rule, m in p[kind][method].items():
                        self.assertEqual(m, class_metrics(m[matrix]))
                        self.assertEqual(np.sum(m[matrix], axis=1).tolist(), p[kind + "_counts"])
                        self.assertEqual(m["false_alerts"], p[kind]["plain"][rule]["false_alerts"])
                        self.assertEqual(m["missed_attacks"], p[kind]["plain"][rule]["missed_attacks"])
