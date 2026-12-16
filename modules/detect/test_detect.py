"""Jalankan dari root repo: python -m unittest modules.detect.test_detect"""

import io
import unittest

import numpy as np
from PIL import Image

from modules.detect import DenStream, analyze_stego
from modules.detect.stego import _flip_negative, _regularized_gamma_q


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


    def test_warmup_images_get_a_final_status(self):
        detector = DenStream(warmup_points=5)
        vectors = [[0, 100 + i, 0, 3] for i in range(4)] + [[50, 9000, 2, 30]]
        for vector in vectors[:4]:
            detector.process({"features": vector})
            self.assertEqual(detector.take_warmup_results(), [])
        detector.process({"features": vectors[4]})
        results = detector.take_warmup_results()
        self.assertEqual([r["is_outlier"] for r in results], [False] * 4 + [True])
        self.assertEqual(detector.take_warmup_results(), [])

    def test_finish_resolves_a_short_stream(self):
        detector = DenStream(warmup_points=8)
        for value in (100, 101, 102):
            detector.process({"features": [0, value, 0, 3]})
        detector.finish()
        self.assertEqual(len(detector.take_warmup_results()), 3)


def photo(seed=3):
    """Pengganti foto: gradasi halus ditambah sedikit noise kamera."""
    random = np.random.default_rng(seed)
    y, x = np.mgrid[0:300, 0:300]
    channels = [128 + 50 * np.sin(x / (30 + 5 * c)) + 40 * np.cos(y / (25 + 4 * c))
                for c in range(3)]
    return np.rint(np.stack(channels, axis=2) + random.normal(0, 1.5, (300, 300, 3))).astype(np.uint8)


def hide(pixels, share, seed=5):
    """Isi sebagian LSB, pada posisi acak, dengan bit acak."""
    random = np.random.default_rng(seed)
    chosen = random.random(pixels.shape) < share
    return np.where(chosen, (pixels & 254) | random.integers(0, 2, pixels.shape), pixels)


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

    def test_rs_estimates_message_length(self):
        for share in (0.0, 0.3, 0.6, 1.0):
            with self.subTest(share):
                result = analyze_stego({"detected_format": "PNG",
                                        "image_bytes": encode(hide(photo(), share))})
                if share < 1:
                    self.assertAlmostEqual(result["rs_rate"], share, delta=0.08)
                else:  # RS kurang presisi saat LSB penuh, tetapi nilainya tetap tinggi
                    self.assertGreater(result["rs_rate"], 0.7)
                self.assertEqual(result["rs_flag"], share > 0)
                self.assertEqual(result["stego_suspected"], share > 0)

    def test_negative_flip_pairs(self):
        self.assertEqual(_flip_negative(np.array([-1, 0, 1, 2, 3, 4])).tolist(),
                         [0, -1, 2, 1, 4, 3])

    def test_palette_image_is_not_tested(self):
        buffer = io.BytesIO()
        Image.fromarray(photo()).convert("P").save(buffer, "PNG")
        result = analyze_stego({"detected_format": "PNG", "image_bytes": buffer.getvalue()})
        self.assertFalse(result["stego_test_supported"])


if __name__ == "__main__":
    unittest.main()
