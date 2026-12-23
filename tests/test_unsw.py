import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from benchmark_unsw import FILES, NORMAL, choose_cutoff, compare, grouped_split, load_flows, metrics


class UnswTests(unittest.TestCase):
    def test_changed_dataset_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / next(iter(FILES))).write_text("id,label\n1,1\n")
            with self.assertRaisesRegex(ValueError, "Unexpected file"):
                load_flows(Path(folder))

    def test_duplicate_inputs_never_cross_partitions(self):
        frame = pd.DataFrame({"dur": np.tile(np.arange(100), 2), "proto": "tcp"})
        groups, parts = grouped_split(frame)
        self.assertEqual(sum(map(len, parts.values())), len(frame))
        self.assertEqual(len(set(np.concatenate(list(parts.values())))), len(frame))
        keys = [set(groups[idx]) for idx in parts.values()]
        self.assertEqual(list(map(len, keys)), [60, 20, 20])
        self.assertTrue(all(keys[i].isdisjoint(keys[j]) for i in range(3) for j in range(i)))
        repeated = grouped_split(frame)[1]
        for name, rows in parts.items():
            np.testing.assert_array_equal(rows, repeated[name])

    def test_budget_is_inclusive_and_never_splits_ties(self):
        scores = np.array([100] * 198 + [8000, 8000])
        self.assertEqual(choose_cutoff(scores, 5), 8001)
        scores[-1] = 9000
        self.assertEqual(choose_cutoff(scores, 5), 8001)
        self.assertEqual(choose_cutoff(np.array([10000]), 5), 10001)
        with self.assertRaises(ValueError):
            choose_cutoff(np.array([]), 5)

    def test_flagging_an_attack_and_naming_it_are_different(self):
        types = np.array([NORMAL, NORMAL, "A", "A", "B"])
        scores = np.array([100, 8000, 9000, 8000, 50])
        names = np.array(["B", "A", "A", "B", "B"])
        result = metrics(types, scores, names, 8000)
        self.assertEqual(result["false_alerts_per_1000_normal"], 500)
        self.assertEqual(result["detected_attacks"], 2)
        self.assertEqual(result["correct_type_and_flag"], 1)
        self.assertEqual(result["missed_attacks"], 1)
        self.assertAlmostEqual(result["precision"], 2 / 3)
        self.assertEqual(result["by_attack"]["B"]["detected"], 0)

    def test_both_models_use_the_same_grouped_split_and_budget(self):
        index = np.arange(400)
        features = pd.DataFrame({
            "dur": index, "proto": "tcp", "state": "FIN", "service": "-",
            "sbytes": index % 3,
        })
        types = np.array([NORMAL, "A", "B"])[index % 3]
        report = compare(features, types)
        self.assertEqual(set(report["models"]), {"binary", "multiclass"})
        for model in report["models"].values():
            self.assertLessEqual(model["validation"]["false_alerts_per_1000_normal"], 5)
            result = model["test"]
            self.assertEqual(result["detected_attacks"] + result["missed_attacks"],
                             report["partitions"]["test"]["attack"])
        self.assertIn("ten_class_macro_f1", report["models"]["multiclass"]["test"])
        self.assertNotIn("ten_class_macro_f1", report["models"]["binary"]["test"])
