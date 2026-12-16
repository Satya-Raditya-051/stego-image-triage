"""Jalankan dari root repo: python -m unittest modules.extract.test_extract"""

import io
import unittest

import numpy as np
from PIL import Image

from modules.extract import compute_steps, extract, load_gray, statistics, to_gray
from modules.extract.features import edge_mask, high_pass, sobel


def encode(pixels, image_format="PNG"):
    """Ubah array piksel menjadi isi file gambar, seperti image_bytes dari Modul 1."""
    buffer = io.BytesIO()
    Image.fromarray(np.asarray(pixels, dtype=np.uint8)).save(buffer, image_format)
    return buffer.getvalue()


def noise(shape, seed=1):
    """Piksel acak. seed tetap, jadi hasil test selalu sama."""
    return np.random.default_rng(seed).integers(0, 256, shape, dtype=np.uint8)


class SlideExampleTest(unittest.TestCase):
    """Contoh hitungan di slide "Edge features"."""

    def test_grayscale_formula(self):
        pixel = np.array([[[100, 150, 200]]])
        self.assertAlmostEqual(float(to_gray(pixel)[0, 0]), 0.299*100 + 0.587*150 + 0.114*200, 3)

    def test_sobel_worked_example(self):
        """Patch 50 50 200 di slide menghasilkan G = 600."""
        patch = np.array([[50, 50, 200]] * 3, dtype=np.float32)
        self.assertEqual(sobel(patch)[0, 0], 600)          # gx = 600, gy = 0
        self.assertEqual(sobel(patch.T)[0, 0], 600)        # gx = 0, gy = 600
        self.assertEqual(sobel(np.full((3, 3), 50, np.float32))[0, 0], 0)

    def test_edge_mask_on_slide_patch(self):
        gray = np.array([[50, 52, 198, 201], [49, 51, 199, 200],
                         [51, 50, 200, 202], [50, 53, 201, 199]], dtype=np.float32)
        # Kedua kolom tengah bergradien tinggi, seperti angka 1 di slide.
        self.assertTrue((sobel(gray) > 500).all())

    def test_residual_kernel(self):
        """r = 4 x 10 - 1 - 2 - 3 - 4 = 30, tetangga diagonal (9) diabaikan."""
        patch = np.array([[9, 1, 9], [2, 10, 3], [9, 4, 9]], dtype=np.float32)
        self.assertEqual(high_pass(patch)[0, 0], 4*10 - 1 - 2 - 3 - 4)


class FeatureTest(unittest.TestCase):
    def test_matches_pixel_by_pixel_calculation(self):
        """Versi cepat harus sama dengan rumus slide yang dihitung satu per satu."""
        pixels = noise((20, 25, 3))
        gray = to_gray(pixels)
        kernel_x = np.array([[-1, 0, 1], [-2, 0, 2], [-1, 0, 1]])
        kernel_y = np.array([[-1, -2, -1], [0, 0, 0], [1, 2, 1]])
        kernel_r = np.array([[0, -1, 0], [-1, 4, -1], [0, -1, 0]])
        gradient = np.zeros((18, 23))
        residual = np.zeros((18, 23))
        for y in range(18):
            for x in range(23):
                patch = gray[y:y+3, x:x+3]
                gradient[y, x] = np.hypot((patch*kernel_x).sum(), (patch*kernel_y).sum())
                residual[y, x] = (patch * kernel_r).sum()
        r = residual[gradient >= np.percentile(gradient, 90)]
        n, mu = len(r), sum(r) / len(r)
        variance = sum((r - mu) ** 2) / n
        sigma = variance ** 0.5
        expected = [mu, variance, sum(((r-mu)/sigma)**3) / n, sum(((r-mu)/sigma)**4) / n]
        np.testing.assert_allclose(extract({"image_bytes": encode(pixels)})["features"],
                                   expected, rtol=1e-3, atol=1e-3)

    def test_mask_keeps_about_ten_percent(self):
        """Mask harus mengambil sekitar 10 persen piksel."""
        mask = edge_mask(sobel(noise((200, 200)).astype(np.float32)))
        self.assertAlmostEqual(mask.mean(), 0.10, delta=0.005)

    def test_kurtosis_of_normal_data_is_three(self):
        """Sebaran normal secara teori punya skewness 0 dan kurtosis 3."""
        result = statistics(np.random.default_rng(1).normal(5, 2, 200_000))
        np.testing.assert_allclose(result, [5, 4, 0, 3], atol=0.06)

    def test_hidden_bits_change_the_features(self):
        """Pada gambar halus, LSB acak harus menaikkan variance."""
        smooth = np.add.outer(np.arange(128), np.arange(128)).astype(np.uint8)
        changed = smooth ^ np.random.default_rng(2).integers(0, 2, smooth.shape, dtype=np.uint8)
        clean = statistics(compute_steps(to_gray(smooth)).residual)
        stego = statistics(compute_steps(to_gray(changed)).residual)
        self.assertGreater(stego[1], clean[1])

    def test_other_record_fields_are_kept(self):
        """SHA-256 dan data lain dari modul sebelumnya tidak boleh hilang."""
        record = {"image_bytes": encode(noise((30, 30, 3))), "sha256": "abc", "file_path": "/a"}
        result = extract(record)
        self.assertEqual(len(result["features"]), 4)
        self.assertEqual({key: result[key] for key in record}, record)

    def test_bad_images_are_reported_not_raised(self):
        """Gambar rusak menghasilkan pesan error, bukan menghentikan program."""
        cases = {
            "teks": b"BM ini hanya teks biasa" * 50,
            "terpotong": encode(noise((64, 64, 3)))[:2000],
            "polos": encode(np.full((50, 50, 3), 80)),
            "terlalu kecil": encode(noise((2, 2, 3))),
        }
        for name, data in cases.items():
            with self.subTest(name):
                result = extract({"image_bytes": data})
                self.assertIsNone(result["features"])
                self.assertTrue(result["extract_error"])

    def test_image_modes(self):
        """Semua mode warna PNG harus bisa dibaca."""
        rgb = Image.fromarray(noise((40, 40, 3)))
        for mode in ("1", "L", "LA", "P", "RGB", "RGBA", "I;16"):
            with self.subTest(mode):
                image = (Image.fromarray(noise((40, 40)).astype(np.uint16) * 257)
                         if mode == "I;16" else rgb.convert(mode))
                buffer = io.BytesIO()
                image.save(buffer, "PNG")
                gray = load_gray(buffer.getvalue())
                self.assertEqual(gray.shape, (40, 40))
                self.assertLessEqual(gray.max(), 255.01)


if __name__ == "__main__":
    unittest.main()
