import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np

from benchmark_models import alert_counts, benchmark, choose_cutoff
from train import CATEGORICAL, NUMERIC, TARGET


def write_example_sessions(path, offset):
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow([*NUMERIC, *CATEGORICAL, TARGET])
        for index in range(32):
            attack = index % 2
            writer.writerow([
                offset + index, 1 + 4 * attack, 40 + index, 0.15 + 0.5 * attack,
                2 * attack, attack, "TCP", "AES", "Chrome", attack,
            ])


class BenchmarkTests(unittest.TestCase):
    def test_equal_scores_cannot_be_split_to_reach_the_alert_limit(self):
        labels = np.array([0, 0, 1, 1])
        scores = np.array([0.9, 0.6, 0.95, 0.6])
        cutoff = choose_cutoff(labels, scores, 0.5)
        self.assertEqual(cutoff, 0.9)
        self.assertEqual(alert_counts(labels, scores, cutoff)["false_alerts"], 1)
        self.assertEqual(alert_counts(labels, scores, cutoff)["missed_attacks"], 1)

    def test_zero_false_alert_budget_can_yield_no_alerts(self):
        labels = np.array([0, 1])
        scores = np.array([0.9, 0.1])
        cutoff = choose_cutoff(labels, scores, 0.0)
        self.assertIsNone(cutoff)
        self.assertEqual(alert_counts(labels, scores, cutoff)["false_alerts"], 0)
        self.assertEqual(alert_counts(labels, scores, cutoff)["missed_attacks"], 1)

    def test_external_evaluation_and_export(self):
        with tempfile.TemporaryDirectory() as directory:
            project_csv = Path(directory) / "project.csv"
            external_csv = Path(directory) / "external.csv"
            write_example_sessions(project_csv, offset=100)
            write_example_sessions(external_csv, offset=200)
            with self.assertRaisesRegex(ValueError, "shares feature rows"):
                benchmark(project_csv, external_csv=project_csv)
            report = benchmark(project_csv, external_csv=external_csv)

        self.assertEqual(report["external_dataset"]["attack_rows"], 16)
        self.assertEqual(report["external_dataset"]["normal_rows"], 16)
        for model in report["models"].values():
            self.assertLessEqual(model["validation"]["false_alert_rate"], 0.005)
            self.assertLessEqual(model["export_max_score_difference"], 1e-6)
            self.assertIn("missed_attacks", model["external_test"])
        self.assertLess(report["models"]["compact"]["onnx_bytes"],
                        report["models"]["baseline"]["onnx_bytes"])


if __name__ == "__main__":
    unittest.main()
