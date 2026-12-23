"""Verify the bundled ONNX model against the scores used in Flutter tests."""

import json
import unittest

from verify_explanations import FIXTURE, demo_fixture


class DemoExplanationTests(unittest.TestCase):
    def test_model_and_explanation_fixture_agree(self):
        saved = json.loads(FIXTURE.read_text(encoding="utf-8"))
        actual = demo_fixture(saved["reference"])
        self.assertEqual(actual["model_sha256"], saved["model_sha256"])
        for number, row in actual["records"].items():
            expected = saved["records"][number]
            self.assertEqual(row["scores_x10000"], expected["scores_x10000"])
            for field, delta in row["changes"].items():
                self.assertAlmostEqual(delta, expected["changes"][field], places=10)
