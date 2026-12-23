import json
import unittest
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
import pandas as pd

from audit_labels import ceiling
from benchmark_full import LABELS, normalize_labels, port_group, split_indices, summary
from plot_classes import render
from validate_flows import development_folds


class FullFlowTests(unittest.TestCase):
    def test_full_report_and_chart_agree_with_all_confusion_matrices(self):
        root = Path(__file__).resolve().parents[1]
        data = json.loads((root / "full-results.json").read_text(encoding="utf-8"))
        self.assertEqual(data["rows"], 2540044)
        self.assertEqual(sum(data["class_counts"]), data["rows"])
        self.assertEqual(data["labels"], LABELS)
        for split in ("grouped", "chronological"):
            part = data[split]
            self.assertEqual(part["shared_groups"], 0)
            self.assertTrue(all(c > 0 for c in part["training_counts"]))
            self.assertEqual(sum(part["training_counts"]), part["training_rows"])
            for name in ("without_ports", "with_port_groups"):
                m = part[name]
                cm = np.asarray(m["confusion_true_rows_predicted_columns"])
                self.assertEqual(cm.shape, (10, 10))
                self.assertEqual(cm.sum(), part["test_rows"])
                self.assertAlmostEqual(m["accuracy"], cm.trace() / cm.sum())
                self.assertAlmostEqual(m["balanced_accuracy"], np.mean(cm.diagonal() / cm.sum(axis=1)))
                self.assertEqual(m["false_alerts"], cm[0, 1:].sum())
                self.assertEqual(m["missed_attacks"], cm[1:, 0].sum())
                for i, label in enumerate(LABELS):
                    self.assertGreater(cm[i].sum(), 0)
                    self.assertEqual(m["by_class"][label], {"rows": cm[i].sum(), "correct": cm[i,i]})
        chart = (root / "docs/class-recall.svg").read_text(encoding="utf-8")
        ElementTree.fromstring(chart)
        self.assertEqual(chart, render(data))

    def test_saved_development_folds_exclude_original_test_and_respect_calibration(self):
        root = Path(__file__).resolve().parents[1]
        data = json.loads((root / "flow-validation.json").read_text(encoding="utf-8"))
        self.assertEqual(data["excluded_test_rows"], 51758)
        self.assertEqual(len(data["folds"]), 3)
        self.assertEqual(sum(f["normal"] + f["attacks"] for f in data["folds"]), 205915)
        for f in data["folds"]:
            for budgets in f["models"].values():
                for budget, result in budgets.items():
                    self.assertLessEqual(1000 * result["calibration_false_alerts"],
                                         int(budget) * result["calibration_normal"])
                    self.assertEqual(result["missed_attacks"] + result["detected_attacks"], f["attacks"])

    def test_inconsistent_labels_limit_accuracy(self):
        result = ceiling({"one": Counter(A=6, B=4), "two": Counter(B=2, C=3)})
        self.assertEqual(result["minimum_errors"], 6)
        self.assertEqual(result["maximum_accuracy"], 9 / 15)
        self.assertEqual(result["conflicting_patterns"], 2)

    def test_no_unknown_labels_are_reassigned_to_normal(self):
        codes = normalize_labels(pd.Series(["", " Backdoors ", " Fuzzers"]), [0, 1, 1])
        self.assertEqual([LABELS[k] for k in codes], ["Normal", "Backdoor", "Fuzzers"])
        for invalid in ("missing", ""):
            with self.assertRaises(ValueError):
                normalize_labels(pd.Series([invalid]), [1])

    def test_port_bands_and_missing_values(self):
        np.testing.assert_array_equal(port_group(pd.Series(["53", "80"])), [53, 80])
        original = pd.Series(["0x000c", "0x20205321", "-", "0", "1023", "1024", "49151", "49152", "65535"])
        np.testing.assert_array_equal(port_group(original), [12, -1, -1, 0, 1023, 1024, 1024, 49152, 49152])

    def test_group_and_time_isolation(self):
        groups = np.array([1, 1, 2, 3, 4, 3, 5, 5, 6])
        later = np.arange(len(groups)) >= 5
        for temporal in (True, False):
            train, test, _ = split_indices(groups, later, temporal)
            self.assertFalse(set(groups[train]) & set(groups[test]))
            if temporal:
                self.assertFalse(later[train].any())
                np.testing.assert_array_equal(test, np.flatnonzero(later))
                self.assertNotIn(3, groups[train])

    def test_development_folds_cover_each_row_once_and_exclude_reserved_rows(self):
        groups = np.repeat(np.arange(150), 2)
        development = np.arange(240)
        scored = []
        for fit, calibration, held in development_folds(groups, development):
            scored.extend(held)
            for left, right in [(fit, calibration), (fit, held), (calibration, held)]:
                self.assertFalse(set(groups[left]) & set(groups[right]))
            self.assertEqual(set(np.concatenate([fit, calibration, held])), set(development))
        np.testing.assert_array_equal(sorted(scored), development)

    def test_naming_wrong_type_counts_as_error(self):
        truth = np.arange(10)
        guesses = truth.copy()
        guesses[1] = 2
        result = summary(truth, guesses)
        self.assertEqual(result["accuracy"], 0.9)
        self.assertEqual(result["missed_attacks"], 0)
        self.assertAlmostEqual(result["correct_attack_type_fraction"], 8 / 9)
