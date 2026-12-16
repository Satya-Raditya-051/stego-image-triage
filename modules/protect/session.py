"""Alur utama Modul 2 (Protect): menjaga bukti sejak dibuka sampai selesai diproses.

Tiga tahap:
    1. SEBELUM  hash seluruh disk image            -> entri "evidence_opened"
    2. SELAMA   hash setiap gambar, lalu teruskan  -> entri "image_hashed"
    3. SESUDAH  hash ulang disk image, bandingkan  -> entri "evidence_verified"

Hash disk image membuktikan bukti tidak berubah. Hash per gambar menghubungkan
setiap temuan di laporan dengan file yang tepat.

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

# Disk image bisa berukuran puluhan GB, jadi tidak dimuat ke RAM sekaligus.
CHUNK_SIZE = 1024 * 1024  # baca 1 MiB per langkah agar hemat RAM


class EvidenceChangedError(Exception):
    """Hash bukti sesudah proses berbeda dari hash sebelum proses."""


def evidence_files(evidence_path):
    """Daftar file pembentuk bukti. E01 bisa terdiri dari banyak segmen."""
    if not os.path.isfile(evidence_path):
        raise FileNotFoundError(f"Disk image tidak ditemukan: {evidence_path}")
    # E01 besar dipecah menjadi .E01, .E02, dan seterusnya. Semua segmen adalah bukti,
    # jadi semuanya harus di-hash.
    if evidence_path.lower().endswith(".e01"):
        import pyewf  # hanya diperlukan untuk E01
        return sorted(pyewf.glob(evidence_path))
    return [evidence_path]


def _hash_file(path):
    """SHA-256 satu file. Hasilnya sama dengan perintah sha256sum di Linux."""
    # Objek penghitung SHA-256, masih kosong.
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as source:  # "rb": hanya membaca, tidak bisa menulis
        # File dibaca sepotong demi sepotong. update() melanjutkan perhitungan,
        # jadi hasilnya sama dengan meng-hash seluruh file sekaligus.
        while chunk := source.read(CHUNK_SIZE):
            digest.update(chunk)
            size += len(chunk)
    # hexdigest() mengubah hasil 256 bit menjadi 64 karakter heksadesimal.
    return {"name": os.path.basename(path), "size_bytes": size, "sha256": digest.hexdigest()}


def hash_evidence(evidence_path):
    """SHA-256 setiap file bukti, sebagai list (satu item untuk raw)."""
    return [_hash_file(path) for path in evidence_files(evidence_path)]


class ProtectSession:
    """Satu kali pemeriksaan bukti, dari hash awal sampai verifikasi akhir."""

    def __init__(self, evidence_path, log_path, examiner):
        # Path lengkap dicatat supaya jelas file mana yang diperiksa.
        self.evidence_path = os.path.abspath(evidence_path)
        self.log_path = os.path.abspath(log_path)
        self.examiner = examiner
        self.run_id = uuid.uuid4().hex[:12]  # pembeda jika satu log berisi beberapa run
        self.images_hashed = 0
        self.unchanged = None  # baru diketahui setelah verifikasi akhir
        self.head_hash = None
        # Menjadi True hanya jika semua gambar dari Modul 1 sudah diproses.
        self._stream_finished = False

    def __enter__(self):
        """Tahap 1, dijalankan otomatis saat masuk blok "with"."""
        # Pengaman: log tidak boleh ditulis ke file bukti.
        for path in evidence_files(self.evidence_path):
            if os.path.exists(self.log_path) and os.path.samefile(path, self.log_path):
                raise ValueError("Path custody log sama dengan file bukti.")

        # Membuka log lama sekaligus memeriksa rantainya. Log yang rusak ditolak di sini.
        self._log = CustodyLog(self.log_path)
        try:
            self._before = hash_evidence(self.evidence_path)  # pembanding untuk tahap 3
            self._append(
                "evidence_opened",
                evidence_path=self.evidence_path,
                host=platform.node(),
                files=self._before,
            )
            # Pastikan hash awal benar-benar tersimpan sebelum proses dimulai.
            self._log.sync()
        # Jika persiapan gagal, tutup log dulu lalu teruskan error-nya.
        except BaseException:
            self._log.close()
            raise
        return self

    def protect(self, records):
        """Tahap 2: hash dan catat setiap gambar, lalu teruskan satu per satu.

        Fungsi ini generator. Gambar berikutnya baru diambil dari disk image
        setelah gambar sebelumnya selesai diproses, jadi RAM tetap kecil.
        """
        for record in records:
            # Yang di-hash adalah isi file gambar, bukan nama atau waktunya. Mengganti nama
            # file tidak mengubah hash.
            image_bytes = record["image_bytes"]
            sha256 = hashlib.sha256(image_bytes).hexdigest()
            self._append(
                "image_hashed",
                # Lokasi lengkap di disk image: path, partisi, dan inode, agar bisa ditemukan lagi.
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
            # Isi gambar tidak diubah, record hanya ditambah kolom sha256.
            yield {**record, "sha256": sha256}
        # Baris ini hanya tercapai jika perulangan selesai tanpa berhenti di tengah.
        self._stream_finished = True

    def __exit__(self, exc_type, exc, traceback):
        """Tahap 3, dijalankan otomatis saat keluar blok "with", termasuk saat error."""
        error = None
        try:
            try:
                # Hash ulang dari awal. Jika file bukti hilang atau tidak terbaca, dicatat sebagai
                # berubah beserta alasannya.
                after = hash_evidence(self.evidence_path)
            except (OSError, RuntimeError) as err:
                after, error = [], str(err)
            # Inti pembuktian: nama, ukuran, dan SHA-256 harus sama persis.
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
            # Hash entri terakhir, perlu disalin ke laporan sebagai pembanding di luar log.
            self.head_hash = self._log.head_hash
        finally:
            self._log.close()

        # Jangan menutupi error asli dari pipeline.
        if not self.unchanged and exc_type is None:
            raise EvidenceChangedError(f"Bukti berubah selama proses: {self.evidence_path}")
        # False berarti error dari dalam blok "with" tetap muncul, tidak disembunyikan.
        return False

    def _append(self, event, **details):
        """Setiap entri selalu memuat run_id dan nama pemeriksa."""
        return self._log.append(event, run_id=self.run_id, examiner=self.examiner, **details)
