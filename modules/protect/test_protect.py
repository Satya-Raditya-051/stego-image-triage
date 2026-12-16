"""Jalankan dari root repo: python -m unittest modules.protect.test_protect"""

import hashlib
import json
import os
import tempfile
import unittest

from modules.protect import (
    CustodyLogError, EvidenceChangedError, ProtectSession, verify_log,
)


def make_record(number, data):
    """Record tiruan dengan bentuk yang sama seperti keluaran Modul 1."""
    return {
        "partition": 2, "file_path": f"/foto/{number}.png", "inode": number,
        "size_bytes": len(data), "image_bytes": data,
    }


class ProtectTest(unittest.TestCase):
    def setUp(self):
        """Dijalankan sebelum setiap test: bukti dan log baru di folder sementara."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.evidence = os.path.join(folder.name, "evidence.raw")
        self.log = os.path.join(folder.name, "output", "custody.jsonl")
        with open(self.evidence, "wb") as file:
            file.write(b"isi disk image" * 1000)
        self.images = [make_record(n, bytes([n]) * 600) for n in (1, 2, 3)]

    def run_session(self):
        """Satu pemeriksaan lengkap dari hash awal sampai hash akhir."""
        with ProtectSession(self.evidence, self.log, "penguji") as session:
            return session, list(session.protect(iter(self.images)))

    def read_lines(self):
        with open(self.log, "rb") as file:
            return file.readlines()

    def write_lines(self, lines):
        with open(self.log, "wb") as file:
            file.writelines(lines)

    def test_hashes_and_event_order(self):
        """Hash harus benar dan urutan kejadiannya: dibuka, di-hash, diverifikasi."""
        session, records = self.run_session()
        entries = [json.loads(line) for line in self.read_lines()]
        self.assertEqual(
            [e["event"] for e in entries],
            ["evidence_opened"] + ["image_hashed"] * 3 + ["evidence_verified"],
        )
        for image, record, entry in zip(self.images, records, entries[1:4]):
            expected = hashlib.sha256(image["image_bytes"]).hexdigest()
            self.assertEqual(record["sha256"], expected)
            self.assertEqual(entry["sha256"], expected)
            self.assertEqual(record["image_bytes"], image["image_bytes"])
        with open(self.evidence, "rb") as file:
            expected = hashlib.sha256(file.read()).hexdigest()
        self.assertEqual(entries[0]["files"][0]["sha256"], expected)
        self.assertTrue(entries[-1]["unchanged"])
        self.assertTrue(entries[-1]["completed"])
        self.assertEqual(verify_log(self.log).head_hash, session.head_hash)

    def test_image_is_logged_before_it_is_passed_on(self):
        """Gambar harus sudah tercatat saat diterima modul berikutnya."""
        with ProtectSession(self.evidence, self.log, "penguji") as session:
            stream = session.protect(iter(self.images))
            next(stream)
            # Hanya gambar pertama yang diproses: benar-benar satu per satu.
            self.assertEqual(len(self.read_lines()), 2)
            list(stream)

    def test_second_run_only_appends(self):
        """Append only: isi log lama tidak boleh berubah sedikit pun."""
        self.run_session()
        first = b"".join(self.read_lines())
        self.run_session()
        self.assertTrue(b"".join(self.read_lines()).startswith(first))
        check = verify_log(self.log)
        self.assertTrue(check.ok)
        self.assertEqual(check.entries, 10)

    def test_tampered_log_is_detected_and_refused(self):
        """Empat cara merusak log, semuanya harus ketahuan dan log-nya ditolak."""
        self.run_session()
        original = self.read_lines()
        cases = {
            "edit": [l.replace(b"/foto/2.png", b"/foto/9.png") for l in original],
            "hapus": original[:2] + original[3:],
            "tukar": [original[0], original[2], original[1]] + original[3:],
            "terpotong": original[:-1] + [original[-1][:-10]],
        }
        for name, lines in cases.items():
            with self.subTest(name):
                self.write_lines(lines)
                self.assertFalse(verify_log(self.log).ok)
                with self.assertRaises(CustodyLogError):
                    self.run_session()
                self.assertEqual(self.read_lines(), lines)

    def test_changed_evidence_is_detected(self):
        """Mengubah satu byte bukti di tengah proses harus ketahuan."""
        with self.assertRaises(EvidenceChangedError):
            with ProtectSession(self.evidence, self.log, "penguji") as session:
                list(session.protect(iter(self.images)))
                with open(self.evidence, "r+b") as file:
                    file.write(b"X")  # ukuran tetap, satu byte berubah
        last = json.loads(self.read_lines()[-1])
        self.assertFalse(last["unchanged"])

    def test_pipeline_error_is_recorded_not_hidden(self):
        """Error di modul lain harus tercatat dan tetap terlihat."""
        with self.assertRaises(ZeroDivisionError):
            with ProtectSession(self.evidence, self.log, "penguji") as session:
                next(session.protect(iter(self.images)))
                # Sengaja dibuat error, seolah-olah modul berikutnya gagal.
                1 / 0
        last = json.loads(self.read_lines()[-1])
        self.assertFalse(last["completed"])
        self.assertTrue(last["unchanged"])
        self.assertEqual(last["error"], "ZeroDivisionError")

    def test_log_path_must_not_be_the_evidence(self):
        """Salah mengisi path log tidak boleh merusak bukti."""
        with open(self.evidence, "rb") as file:
            before = file.read()
        with self.assertRaises(ValueError):
            with ProtectSession(self.evidence, self.evidence, "penguji"):
                pass
        with open(self.evidence, "rb") as file:
            self.assertEqual(file.read(), before)


if __name__ == "__main__":
    unittest.main()
