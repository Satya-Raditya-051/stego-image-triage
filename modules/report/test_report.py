"""Menguji Modul 5. Jalankan dari root repo: python -m unittest modules.report.test_report"""

import io
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from modules.protect import ProtectSession
from modules.report import message, rank, read_message, write_report

TEXT = "Ketemu di gudang lama jam 9 malam."


def cover(mode="RGB", size=(90, 70), seed=1):
    """Gambar acak, jadi LSB-nya juga acak seperti foto yang berderau."""
    shape = (size[1], size[0]) if mode == "L" else (size[1], size[0], len(mode))
    return np.random.default_rng(seed).integers(40, 200, shape, dtype=np.uint8)


def hide(pixels, data, channels=None, columns=False, bitorder="big"):
    """Sisipkan data ke LSB, berurutan dari piksel pertama."""
    pixels = pixels.copy().reshape(*pixels.shape[:2], -1)
    view = pixels.transpose(1, 0, 2) if columns else pixels
    flat = view.reshape(-1, view.shape[2]).copy()
    channels = channels or list(range(flat.shape[1]))
    bits = np.unpackbits(np.frombuffer(data, np.uint8), bitorder=bitorder)
    chosen = flat[:, channels].reshape(-1)
    chosen[:len(bits)] = (chosen[:len(bits)] & 254) | bits
    flat[:, channels] = chosen.reshape(-1, len(channels))
    result = flat.reshape(view.shape)
    return (result.transpose(1, 0, 2) if columns else result).squeeze()


def record(pixels, image_format="PNG", **extra):
    buffer = io.BytesIO()
    Image.fromarray(pixels).save(buffer, "PPM" if image_format == "NETPBM" else image_format)
    return {"image_bytes": buffer.getvalue(), "detected_format": image_format, **extra}


class MessageTest(unittest.TestCase):
    def read(self, pixels, **extra):
        return read_message(record(pixels, **extra))["message_text"]

    def test_common_layouts(self):
        """Urutan kanal dan arah yang umum dipakai program LSB."""
        data = TEXT.encode() + b"\0"
        for options in ({}, {"channels": [2, 1, 0]}, {"channels": [0]}, {"channels": [1]},
                        {"channels": [2]}, {"columns": True}, {"bitorder": "little"}):
            with self.subTest(options):
                self.assertEqual(self.read(hide(cover(), data, **options)), TEXT)
        self.assertEqual(self.read(hide(cover("L"), data)), TEXT)
        self.assertEqual(self.read(hide(cover("RGBA"), data)), TEXT)

    def test_formats(self):
        for image_format in ("PNG", "BMP", "NETPBM"):
            with self.subTest(image_format):
                pixels = hide(cover(), TEXT.encode() + b"\0")
                self.assertEqual(self.read(pixels, image_format=image_format), TEXT)

    def test_short_messages_with_clear_ending(self):
        """Pesan pendek tetap terbaca jika panjang atau akhirnya ditandai."""
        for data in (b"5:HALO!", b"HALO#####", b"HALO\xff\xfe", b"HALO\0\0\0",
                     b"\0\0\0\x04HALO", b"\0\0\0\x20HALO", b"\x04\0\0\0HALO"):
            with self.subTest(data):
                self.assertIn("HALO", self.read(hide(cover(), data)) or "")

    def test_first_letters_are_not_taken_as_length(self):
        """"Ke" pernah terbaca sebagai angka panjang, sehingga pesannya terpotong."""
        self.assertEqual(self.read(hide(cover(), (TEXT * 60).encode()))[:6], "Ketemu")

    def test_three_pixels_per_letter(self):
        pixels = cover()
        flat = pixels.reshape(-1)
        for index, letter in enumerate(TEXT.encode()):
            bits = [int(bit) for bit in f"{letter:08b}"] + [int(index == len(TEXT) - 1)]
            flat[index * 9:index * 9 + 9] = (flat[index * 9:index * 9 + 9] & 254) | bits
        self.assertEqual(self.read(pixels), TEXT)

    def test_hidden_file_is_named(self):
        self.assertIn("ZIP", self.read(hide(cover(), b"PK\x03\x04" + bytes(50))))

    def test_clean_and_encrypted_give_nothing(self):
        for seed in range(150):
            self.assertIsNone(self.read(cover(seed=seed)))
        for value in (0, 127, 255):
            self.assertIsNone(self.read(np.full((70, 90, 3), value, np.uint8)))

    def test_unreadable_images_do_not_crash(self):
        for data in (b"", b"\x89PNG\r\n\x1a\nrusak", b"BM" + bytes(100)):
            for image_format in ("PNG", "BMP", "JPEG", None):
                result = read_message({"image_bytes": data, "detected_format": image_format})
                self.assertIsNone(result["message_text"])
        self.assertIsNone(self.read(np.zeros((1, 1, 3), np.uint8)))

    def test_zsteg_is_used_only_for_unread_suspects(self):
        """Program zsteg ditiru, jadi yang diuji adalah cara membaca hasilnya."""
        # Dua baris pertama adalah tebakan salah yang pernah muncul dari zsteg asli.
        output = ('b4,b,lsb,xY         .. text: "S#GFzvgDeUvVVxxvw"\n'
                  'b2,r,lsb,xy         .. text: "G^bRRRVvRrc\\\\n^G^bRRRVvRrc"\n'
                  f'b2,rgb,lsb,xy       .. text: "{TEXT}"\n')
        done = subprocess.CompletedProcess([], 0, output, "")
        with patch.object(message, "find_zsteg", return_value="zsteg"), \
                patch.object(message.subprocess, "run", return_value=done) as run:
            self.assertIsNone(self.read(cover()))
            run.assert_not_called()
            result = read_message(record(cover(), stego_suspected=True))
            self.assertEqual((result["message_text"], result["message_tool"]), (TEXT, "zsteg"))
            run.side_effect = subprocess.TimeoutExpired("zsteg", 20)
            self.assertIsNone(self.read(cover(), stego_suspected=True))


    @unittest.skipUnless(message.find_zsteg(), "zsteg tidak terpasang")
    def test_real_zsteg_reads_second_bit(self):
        """Dua bit terakhir tidak dicoba pembaca bawaan, jadi ini tugas zsteg."""
        pixels = cover()
        bits = np.unpackbits(np.frombuffer(TEXT.encode() * 4, np.uint8)).reshape(-1, 2)
        flat = pixels.reshape(-1)
        flat[:len(bits)] = (flat[:len(bits)] & 252) | (bits[:, 0] * 2 + bits[:, 1])
        result = read_message(record(pixels, stego_suspected=True))
        self.assertEqual(result["message_tool"], "zsteg")
        self.assertIn(TEXT, result["message_text"])


class ReportTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = lambda name: os.path.join(folder.name, name)
        with open(self.path("bukti.raw"), "wb") as file:
            file.write(b"bukti")

    def report(self, records):
        with ProtectSession(self.path("bukti.raw"), self.path("log.jsonl"), "<Penguji>") as session:
            list(session.protect([]))
        write_report(records, self.path("hasil/report.html"), self.path("log.jsonl"),
                     session.run_id)
        with open(self.path("hasil/report.html"), encoding="utf-8") as file:
            return file.read(), session

    def test_names_and_messages_cannot_inject_html(self):
        """Nama file dan pesan dibuat pihak lain, jadi harus tampil sebagai teks."""
        page, session = self.report([{
            "file_path": "/<img src=x onerror=alert(1)>.png", "detected_format": "PNG",
            "message_text": "<script>alert(1)</script>", "message_tool": "x",
            "message_method": "y", "mtime_utc": "2026-12-16 01:02:03 UTC"}])
        self.assertNotIn("<script", page)
        self.assertNotIn("<img src=x", page)
        self.assertNotIn("<Penguji>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("2026-12-16 01:02:03", page)
        self.assertIn(session.head_hash, page)

    def test_empty_report(self):
        # Tanpa gambar yang diuji, laporan tidak boleh menyimpulkan bukti bersih.
        self.assertIn("Tidak ada gambar yang berhasil diuji", self.report([])[0])

    def test_report_distinguishes_untested_unsupported_and_skipped(self):
        # Ketiga status ini berbeda dan harus tampak berbeda di tabel laporan.
        records = [
            {"file_path": "/a.jpg", "detected_format": "JPEG",
             "stego_test_supported": False, "stego_test_error": "format JPEG tidak didukung",
             "detection_status": "inlier", "is_outlier": False},
            {"file_path": "/b.png", "detected_format": "PNG",
             "stego_test_supported": None, "detection_status": "inlier", "is_outlier": False},
            {"file_path": "/c.png", "detected_format": "PNG",
             "stego_test_supported": None, "detection_status": "skipped", "is_outlier": None},
        ]
        page, _ = self.report(records)
        self.assertIn("uji tidak didukung: format JPEG tidak didukung", page)
        self.assertIn("belum diuji: bukan outlier", page)
        self.assertIn("belum diuji: fitur tidak tersedia", page)
        self.assertIn("tidak dikelompokkan", page)
        self.assertIn("2</b>belum diuji", page)

    def test_incomplete_run_does_not_overwrite_previous_report(self):
        # Laporan lama harus tetap ada jika run yang diminta tidak lengkap.
        report_path = self.path("report.html")
        with open(report_path, "w", encoding="utf-8") as file:
            file.write("laporan lama")
        with ProtectSession(self.path("bukti.raw"), self.path("log.jsonl"), "Penguji") as session:
            pass
        with self.assertRaisesRegex(ValueError, "belum selesai"):
            write_report([], report_path, self.path("log.jsonl"), session.run_id)
        with open(report_path, encoding="utf-8") as file:
            self.assertEqual(file.read(), "laporan lama")

    def test_rank(self):
        records = [{"n": 1, "stego_suspected": True, "rs_rate": 0.2},
                   {"n": 2, "stego_suspected": True, "rs_rate": 0.9},
                   {"n": 3, "message_text": "halo", "rs_rate": None}, {"n": 4}]
        self.assertEqual([item["n"] for item in rank(records)], [3, 2, 1, 4])


if __name__ == "__main__":
    unittest.main()
