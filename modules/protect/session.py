"""Alur utama Modul 2: menjaga bukti sejak dibuka sampai selesai diproses.

Contoh pemakaian di pipeline:

    with ProtectSession("evidence.raw", "output/custody.jsonl", "Nama") as session:
        for record in session.protect(stream_images_from_disk("evidence.raw")):
            ...  # Modul 3 dan 4; record sudah berisi "sha256"

Saat blok "with" selesai, bukti di-hash ulang dan dibandingkan dengan hash awal.
"""

import hashlib
import os
import platform
import uuid

from .custody_log import CustodyLog

CHUNK_SIZE = 1024 * 1024  # baca 1 MiB per langkah agar hemat RAM


class EvidenceChangedError(Exception):
    """Hash bukti sesudah proses berbeda dari hash sebelum proses."""


def evidence_files(evidence_path):
    """Daftar file pembentuk bukti. E01 bisa terdiri dari banyak segmen."""
    if not os.path.isfile(evidence_path):
        raise FileNotFoundError(f"Disk image tidak ditemukan: {evidence_path}")
    if evidence_path.lower().endswith(".e01"):
        import pyewf  # hanya diperlukan untuk E01
        return sorted(pyewf.glob(evidence_path))
    return [evidence_path]


def _hash_file(path):
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as source:  # "rb": hanya membaca, tidak bisa menulis
        while chunk := source.read(CHUNK_SIZE):
            digest.update(chunk)
            size += len(chunk)
    return {"name": os.path.basename(path), "size_bytes": size, "sha256": digest.hexdigest()}


def hash_evidence(evidence_path):
    """SHA-256 setiap file bukti, sebagai list (satu item untuk raw)."""
    return [_hash_file(path) for path in evidence_files(evidence_path)]


class ProtectSession:
    """Satu kali pemeriksaan bukti, dari hash awal sampai verifikasi akhir."""

    def __init__(self, evidence_path, log_path, examiner):
        self.evidence_path = os.path.abspath(evidence_path)
        self.log_path = os.path.abspath(log_path)
        self.examiner = examiner
        self.run_id = uuid.uuid4().hex[:12]  # pembeda jika satu log berisi beberapa run
        self.images_hashed = 0
        self.unchanged = None  # baru diketahui setelah verifikasi akhir
        self.head_hash = None
        self._stream_finished = False

    def __enter__(self):
        # Pengaman: log tidak boleh ditulis ke file bukti.
        for path in evidence_files(self.evidence_path):
            if os.path.exists(self.log_path) and os.path.samefile(path, self.log_path):
                raise ValueError("Path custody log sama dengan file bukti.")

        self._log = CustodyLog(self.log_path)
        try:
            self._before = hash_evidence(self.evidence_path)
            self._append(
                "evidence_opened",
                evidence_path=self.evidence_path,
                host=platform.node(),
                files=self._before,
            )
            self._log.sync()
        except BaseException:
            self._log.close()
            raise
        return self

    def protect(self, records):
        """Hash dan catat setiap gambar, lalu teruskan satu per satu."""
        for record in records:
            image_bytes = record["image_bytes"]
            sha256 = hashlib.sha256(image_bytes).hexdigest()
            self._append(
                "image_hashed",
                file_path=record["file_path"],
                partition=record["partition"],
                inode=record["inode"],
                size_bytes=record["size_bytes"],
                # False jika Modul 1 hanya mendapat sebagian isi file
                read_complete=len(image_bytes) == record["size_bytes"],
                sha256=sha256,
            )
            self.images_hashed += 1
            # Dicatat dulu, baru diteruskan: tidak ada gambar diproses tanpa jejak.
            yield {**record, "sha256": sha256}
        self._stream_finished = True

    def __exit__(self, exc_type, exc, traceback):
        error = None
        try:
            try:
                after = hash_evidence(self.evidence_path)
            except (OSError, RuntimeError) as err:
                after, error = [], str(err)
            self.unchanged = after == self._before
            self._append(
                "evidence_verified",
                unchanged=self.unchanged,
                # False jika pipeline gagal atau berhenti sebelum gambar terakhir
                completed=exc_type is None and self._stream_finished,
                images_hashed=self.images_hashed,
                files=after,
                error=error or (exc_type.__name__ if exc_type else None),
            )
            self.head_hash = self._log.head_hash
        finally:
            self._log.close()

        # Jangan menutupi error asli dari pipeline.
        if not self.unchanged and exc_type is None:
            raise EvidenceChangedError(f"Bukti berubah selama proses: {self.evidence_path}")
        return False

    def _append(self, event, **details):
        return self._log.append(event, run_id=self.run_id, examiner=self.examiner, **details)
