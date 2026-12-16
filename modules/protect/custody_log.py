"""Custody log append-only (custody.jsonl) dengan rantai hash.

Satu baris = satu entri JSON. Setiap entri menyimpan hash entri sebelumnya
(prev_hash) dan hash dirinya sendiri (entry_hash), sehingga entri yang diubah,
disisipkan, atau dihapus di tengah log akan memutus rantai.

    entri 1            entri 2            entri 3
    prev: 000...       prev: AAA          prev: BBB
    hash: AAA    --->  hash: BBB    --->  hash: CCC   <- head_hash

Contoh: jika isi entri 2 diedit, hash-nya tidak cocok lagi. Jika hash-nya ikut
dihitung ulang, prev pada entri 3 yang tidak cocok.

Batasannya: rantai tidak bisa mendeteksi entri TERAKHIR yang dihapus, atau log
yang ditulis ulang seluruhnya. Karena itu head_hash perlu dicatat juga di luar
log, misalnya di laporan akhir.
"""

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone

GENESIS_HASH = "0" * 64  # prev_hash untuk entri pertama


class CustodyLogError(Exception):
    """Log yang sudah ada rusak atau pernah diubah."""


@dataclass
class LogCheck:
    """Hasil pemeriksaan custody log."""
    ok: bool
    entries: int      # jumlah entri valid sebelum masalah pertama
    head_hash: str    # entry_hash dari entri valid terakhir
    error: str = ""


def _entry_hash(entry):
    """SHA-256 dari isi entri, tanpa field entry_hash itu sendiri."""
    # entry_hash tidak ikut dihitung, karena nilainya justru hasil perhitungan ini.
    content = {key: value for key, value in entry.items() if key != "entry_hash"}
    # Urutan key dan spasi dibuat tetap agar isi yang sama selalu menghasilkan hash sama.
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"))
    # Teks JSON diubah menjadi byte dulu, karena SHA-256 bekerja pada byte.
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def verify_log(log_path):
    """Periksa seluruh rantai dan berhenti di masalah pertama."""
    # count = jumlah entri yang sudah lolos, head = hash entri terakhir yang lolos.
    count = 0
    head = GENESIS_HASH

    def broken(reason):
        """Hasil "bermasalah", lengkap dengan nomor baris dan alasannya."""
        return LogCheck(False, count, head, f"baris {count + 1}: {reason}")

    # Setiap baris harus lolos semua pemeriksaan berikut, dari awal sampai akhir.
    with open(log_path, "rb") as log_file:
        for line in log_file:
            # Entri yang utuh selalu diakhiri baris baru. Jika tidak, penulisannya terputus.
            if not line.endswith(b"\n"):
                return broken("entri terpotong")
            try:
                entry = json.loads(line)
            except ValueError:
                return broken("bukan JSON yang valid")
            if not isinstance(entry, dict):
                return broken("bukan entri custody log")
            # Nomor urut harus 1, 2, 3, ... tanpa loncat.
            if entry.get("seq") != count + 1:
                return broken("nomor urut tidak sesuai")
            # Sambungan ke entri sebelumnya: mendeteksi entri yang dihapus atau disisipkan.
            if entry.get("prev_hash") != head:
                return broken("prev_hash tidak cocok dengan entri sebelumnya")
            # Hash dihitung ulang dari isinya: mendeteksi isi yang diedit.
            if entry.get("entry_hash") != _entry_hash(entry):
                return broken("isi entri sudah berubah")
            count += 1
            # Entri ini lolos, jadi hash-nya menjadi patokan untuk entri berikutnya.
            head = entry["entry_hash"]

    return LogCheck(True, count, head)


class CustodyLog:
    """Penulis log. Entri lama tidak pernah ditimpa, hanya ditambah."""

    def __init__(self, log_path):
        self.path = os.path.abspath(log_path)
        self._seq = 0
        self.head_hash = GENESIS_HASH

        if os.path.exists(self.path):
            # Jangan menyambung log yang sudah tidak bisa dipercaya.
            check = verify_log(self.path)
            if not check.ok:
                raise CustodyLogError(f"Custody log bermasalah: {self.path} ({check.error})")
            # Lanjutkan nomor urut dan rantai dari entri terakhir yang sudah ada.
            self._seq = check.entries
            self.head_hash = check.head_hash

        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        # Mode "a": sistem operasi selalu menulis di akhir file.
        self._file = open(self.path, "a", encoding="utf-8", newline="\n")

    def append(self, event, **details):
        """Tambahkan satu entri dan kembalikan entri tersebut."""
        entry = {
            "seq": self._seq + 1,
            # Selalu UTC, jadi tidak bergantung pada zona waktu komputer pemeriksa.
            "time_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "event": event,
            **details,
            "prev_hash": self.head_hash,  # pengikat ke entri sebelumnya
        }
        # Dihitung paling akhir karena mencakup semua isi di atas, termasuk prev_hash.
        entry["entry_hash"] = _entry_hash(entry)
        # Satu entri = satu baris, sehingga entri baru cukup ditambahkan di akhir file.
        self._file.write(json.dumps(entry) + "\n")
        self._file.flush()  # entri tetap tersimpan walau program berhenti mendadak
        # Siapkan patokan untuk entri berikutnya.
        self._seq = entry["seq"]
        self.head_hash = entry["entry_hash"]
        return entry

    def sync(self):
        """Paksa data benar-benar tertulis ke disk fisik."""
        self._file.flush()
        os.fsync(self._file.fileno())

    def close(self):
        """Simpan semua data ke disk, lalu tutup file."""
        if not self._file.closed:
            self.sync()
            self._file.close()
