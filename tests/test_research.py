import json
import unittest
from pathlib import Path
from xml.etree import ElementTree

import numpy as np

from research_unsw import LIMIT, VOTERS, decisions, evaluate, training_weights
from plot_unsw import render


class ResearchTests(unittest.TestCase):
    def test_published_results_are_consistent_with_split_and_chart(self):
        root = Path(__file__).resolve().parents[1]
        report = json.loads((root / "unsw-research.json").read_text(encoding="utf-8"))
        baseline = json.loads((root / "unsw-benchmark.json").read_text(encoding="utf-8"))
        self.assertEqual(report["dataset_sha256"], baseline["sha256"])
        self.assertEqual(report["ensemble_members"], list(VOTERS))
        self.assertEqual(len(report["models"]), 11)
        self.assertEqual(report["validation_limit_per_1000"], LIMIT)
        for name, model in report["models"].items():
            with self.subTest(name=name):
                self.assertLessEqual(model["validation"]["false_alerts_per_1000_normal"], LIMIT)
                for part in ("validation", "test"):
                    split = baseline["partitions"][part]
                    self.assertEqual(report["partitions"][part], split["rows"])
                    m = model[part]
                    rows = m["by_attack"].values()
                    self.assertEqual(sum(row["rows"] for row in rows), split["attack"])
                    self.assertEqual(sum(row["detected"] for row in rows), m["detected_attacks"])
                    self.assertAlmostEqual(m["recall"], m["detected_attacks"] / split["attack"])
                    self.assertAlmostEqual(m["false_alerts_per_1000_normal"],
                                           m["false_alerts"] * 1000 / split["normal"])
                    if name.endswith("multiclass"):
                        correct = sum(row["correct_type_and_flag"] for row in rows)
                        self.assertLessEqual(correct, m["detected_attacks"])
                        self.assertAlmostEqual(m["correct_type_fraction_of_all_attacks"],
                                               correct / split["attack"])
        self.assertEqual(render(report), (root / "docs/unsw-comparison.svg").read_text(encoding="utf-8"))

    def test_chart_distinguishes_detection_from_naming(self):
        report = {
            "validation_limit_per_1000": 5,
            "partitions": {"test": 1000},
            "models": {
                "A & B / binary": {"test": {"recall": 0.9, "false_alerts_per_1000_normal": 4}},
                "C / multiclass": {"test": {
                    "recall": 0.8, "correct_type_fraction_of_all_attacks": 0.6,
                    "false_alerts_per_1000_normal": 6,
                }},
            },
        }
        root = ElementTree.fromstring(render(report))
        labels = [node.text for node in root.iter("{http://www.w3.org/2000/svg}text")]
        self.assertIn("A & B · binary", labels)
        self.assertIn("—", labels)
        self.assertIn("80.00%", labels)
        self.assertIn("60.00%", labels)
        self.assertIn("6.00", labels)

    def test_training_weights_are_normalized_and_favor_the_rare_class(self):
        weights = training_weights(np.array([0, 0, 0, 0, 1]))
        self.assertAlmostEqual(weights.mean(), 1)
        self.assertAlmostEqual(weights[4], 2 * weights[0])

    def test_binary_score_has_no_type_prediction(self):
        scores, names = decisions([[0.25, 0.75]], np.array(["Normal", "Attack"]))
        np.testing.assert_array_equal(scores, [7500])
        self.assertIsNone(names)

    def test_multi_scores_add_attacks_before_rounding(self):
        labels = np.array(["Normal", "A", "B"])
        probabilities = [[0.35, 0.32004, 0.32996], [0.2, 0.6, 0.2], [0.7, 0.1, 0.2]]
        scores, names = decisions(probabilities, labels)
        np.testing.assert_array_equal(scores, [6500, 8000, 3000])
        np.testing.assert_array_equal(names, ["B", "A", "B"])
        result = evaluate(np.array(["A", "A", "Normal"]), scores, names, 6500)
        self.assertEqual(result["detected_attacks"], 2)
        self.assertEqual(result["correct_type_and_flag"], 1)
        self.assertAlmostEqual(result["by_attack"]["A"]["f1"], 2 / 3)

    def test_attack_macro_f1_weights_each_attack_type_equally(self):
        types = np.array(["Normal", "A", "A", "A", "B"])
        result = evaluate(types, np.array([200, 9000, 9000, 9000, 100]),
                          np.array(["A", "A", "A", "A", "B"]), 5000)
        self.assertEqual(result["attack_macro_f1"], 0.5)
        self.assertEqual(result["correct_type_fraction_of_all_attacks"], 0.75)

    def test_invalid_probabilities_fail_closed(self):
        for row in ([0.5, 0.2], [np.nan, 0.2], [1.2, -0.2], [0.2, 0.1, 0.7]):
            with self.assertRaises(ValueError):
                decisions([row], np.array(["Normal", "Attack"]))
