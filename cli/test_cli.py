"""Menguji CLI bersama pipeline Modul 1-4, tanpa disk image sungguhan.

Jalankan dari root repo: python -m unittest cli.test_cli
"""

import csv
import io
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import main
import pipeline
from cli import screens
from cli.theme import console


def make_records(count=12):
    """Gambar seragam seperti keluaran Modul 1, yang terakhir sangat berbeda."""
    random = np.random.default_rng(1)
    for number in range(count):
        spread = 120 if number == count - 1 else 5
        pixels = np.clip(128 + random.normal(0, spread, (64, 64, 3)), 0, 255).astype(np.uint8)
        buffer = io.BytesIO()
        Image.fromarray(pixels).save(buffer, "PNG")
        data = buffer.getvalue()
        yield {"partition": 0, "file_name": f"{number}.png", "file_path": f"/{number}.png",
               "detected_format": "PNG", "extension_mismatch": False, "inode": number,
               "size_bytes": len(data), "image_bytes": data}


class CliTest(unittest.TestCase):
    def setUp(self):
        """Bukti tiruan di folder sementara. Isinya bebas karena Modul 1 diganti make_records."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = lambda name: os.path.join(folder.name, name)
        with open(self.path("bukti.raw"), "wb") as file:
            file.write(b"bukti" * 1000)

    def run_main(self, *args, records=make_records):
        """Jalankan main.py seperti dari terminal, lalu kembalikan exit code dan teksnya."""
        # patch mengganti pembacaan disk image dengan gambar buatan selama test.
        with patch.object(pipeline, "stream_images_from_disk", lambda path: records()), \
                patch.object(screens, "stream_images_from_disk", lambda path: records()), \
                patch.object(sys, "argv", ["main.py", *args]), console.capture() as output:
            code = main.main()
        return code, output.get()

    def run_evidence(self, *extra, **kwargs):
        return self.run_main("run", self.path("bukti.raw"), "--log", self.path("log.jsonl"),
                             "--suspects", self.path("suspects.csv"), *extra, **kwargs)

    def test_run_goes_through_all_modules(self):
        """Pemeriksaan lengkap harus berhasil, dan gambar yang berbeda menjadi outlier."""
        code, output = self.run_evidence()
        self.assertEqual(code, 0, output)
        self.assertIn("BUKTI TIDAK BERUBAH", output)
        self.assertIn("OUTLIER", output)
        self.assertNotIn("Modul", output)
        with open(self.path("suspects.csv"), encoding="utf-8-sig") as file:
            self.assertIn("/11.png", [row["file_path"] for row in csv.DictReader(file)])
        self.assertEqual(self.run_main("verify", "--log", self.path("log.jsonl"))[0], 0)

    def test_every_image_is_tested_even_with_few_images(self):
        """Termasuk saat jumlah gambar kurang dari masa pemanasan DenStream."""
        for count in (1, 4, 8, 9):
            with self.subTest(count):
                code, output = self.run_evidence(records=lambda: make_records(count))
                self.assertEqual(code, 0, output)
                self.assertNotIn("tidak diuji stego", output)

    def test_outliers_only_announces_untested_images(self):
        """Mode sesuai slide harus jujur soal gambar yang tidak diuji."""
        code, output = self.run_evidence("--outliers-only")
        self.assertEqual(code, 0)
        self.assertIn("tidak diuji stego karena bukan outlier", output)

    def test_every_pipeline_stage_has_a_label(self):
        """Tahap baru di pipeline.py harus punya teks di tampilan."""
        stages = []
        with patch.object(pipeline, "stream_images_from_disk", lambda path: make_records()):
            pipeline.run_pipeline(self.path("bukti.raw"), self.path("log.jsonl"), "penguji",
                                  on_stage=stages.append, suspects_path=self.path("s.csv"))
        self.assertLessEqual(set(stages), set(screens.STAGES))

    def test_simulate_does_not_touch_real_output(self):
        """Simulasi tidak boleh menimpa hasil pemeriksaan asli."""
        with patch.object(pipeline, "_write_suspects_csv") as write:
            code, _ = self.run_main("simulate", self.path("bukti.raw"))
        self.assertEqual(code, 0)
        self.assertNotIn(os.path.abspath("output"), os.path.abspath(write.call_args[0][1]))


if __name__ == "__main__":
    unittest.main()
