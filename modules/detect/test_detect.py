"""Jalankan dari root repo: python -m unittest modules.detect.test_detect"""

import io
import unittest

import numpy as np
from PIL import Image

from modules.detect import DenStream, analyze_stego
from modules.detect.stego import _regularized_gamma_q


def encode(pixels, image_format="PNG"):
    buffer = io.BytesIO()
    Image.fromarray(np.asarray(pixels, dtype=np.uint8)).save(buffer, image_format)
    return buffer.getvalue()


class DenStreamTest(unittest.TestCase):
    def test_bootstrap_then_flags_a_distant_feature_vector(self):
        detector = DenStream(warmup_points=4)
        for index in range(4):
            result = detector.process({"features": [index * 0.1, 100 + index, 0.1, 3.0]})
            self.assertEqual(result["detection_status"], "warmup")

        normal = detector.process({"features": [0.1, 101, 0.1, 3.0]})
        unusual = detector.process({"features": [50, 9000, 2.0, 30.0]})
        self.assertFalse(normal["is_outlier"])
        self.assertTrue(unusual["is_outlier"])
        self.assertGreater(unusual["anomaly_score"], detector.epsilon)

    def test_invalid_features_are_skipped_with_reason(self):
        result = DenStream().process({"features": [1, float("nan"), 3, 4]})
        self.assertEqual(result["detection_status"], "skipped")
        self.assertIsNone(result["is_outlier"])
        self.assertTrue(result["detection_error"])

    def test_repeated_outlier_cluster_is_promoted(self):
        detector = DenStream(warmup_points=2, beta=0.2, mu=5)
        detector.process({"features": [0, 0, 0, 0]})
        detector.process({"features": [0.1, 0.1, 0.1, 0.1]})
        first = detector.process({"features": [20, 20, 20, 20]})
        second = detector.process({"features": [20, 20, 20, 20]})
        self.assertTrue(first["is_outlier"])
        self.assertFalse(second["is_outlier"])
        self.assertEqual(second["detection_status"], "cluster_promoted")


class StegoTest(unittest.TestCase):
    def test_chi_square_probability_matches_known_values(self):
        self.assertAlmostEqual(_regularized_gamma_q(0.5, 0.5), 0.3173105, places=6)
        self.assertAlmostEqual(_regularized_gamma_q(1, 1), 0.3678794, places=6)
        self.assertAlmostEqual(_regularized_gamma_q(2, 2), 0.4060058, places=6)

    def test_balanced_pairs_have_high_chi_square_p_value(self):
        values = np.tile(np.arange(256, dtype=np.uint8), 100)
        result = analyze_stego({
            "detected_format": "PNG",
            "image_bytes": encode(values.reshape(160, 160)),
        })
        self.assertTrue(result["stego_test_supported"])
        self.assertAlmostEqual(result["chi_square_p_value"], 1.0)
        self.assertTrue(result["chi_square_flag"])

    def test_jpeg_is_skipped_for_spatial_lsb_tests(self):
        result = analyze_stego({"detected_format": "JPEG", "image_bytes": b""})
        self.assertFalse(result["stego_test_supported"])
        self.assertIsNone(result["stego_suspected"])
        self.assertIn("tidak didukung", result["stego_test_error"])

    def test_rs_test_returns_class_counts_and_indicator(self):
        pixels = np.random.default_rng(4).integers(0, 256, (64, 64, 3), dtype=np.uint8)
        result = analyze_stego({
            "detected_format": "PNG",
            "image_bytes": encode(pixels),
        })
        self.assertTrue(result["stego_test_supported"])
        self.assertIn("regular", result["rs_result"])
        self.assertIn("inverse_singular", result["rs_result"])
        self.assertIsInstance(result["rs_flag"], bool)

    def test_rs_indicator_detects_randomized_lsb_pattern(self):
        base = np.tile(np.arange(256, dtype=np.uint8), (256, 1))
        cover = np.stack((base, np.flipud(base), base), axis=2)
        rng = np.random.default_rng(42)
        embedded = (cover & 0xFE) | rng.integers(0, 2, cover.shape, dtype=np.uint8)
        result = analyze_stego({
            "detected_format": "PNG",
            "image_bytes": encode(embedded),
        })
        self.assertTrue(result["stego_test_supported"])
        self.assertTrue(result["rs_flag"])


if __name__ == "__main__":
    unittest.main()
