"""Penggabungan modul 1-5. Tidak ada kode tampilan di file ini.

Tampilan (folder cli/) memantau proses lewat dua fungsi opsional:
    on_stage(nama)    dipanggil saat tahap baru dimulai
    on_image(record)  dipanggil setelah satu gambar selesai diproses
"""

from modules.collect.collect import stream_images_from_disk
from modules.extract import extract
from modules.protect import ProtectSession

# Ubah False menjadi True setelah modulnya disambungkan di run_pipeline().
MODULES = [
    ("Collect", True),
    ("Protect", True),
    ("Extract", True),
    ("Detect", False),
    ("Report", False),
]


def run_pipeline(evidence, log_path, examiner, on_stage=None, on_image=None):
    """Proses satu disk image dan kembalikan ProtectSession yang sudah selesai."""
    on_stage = on_stage or (lambda name: None)
    on_image = on_image or (lambda record: None)

    on_stage("hash_awal")
    with ProtectSession(evidence, log_path, examiner) as session:
        on_stage("gambar")
        for record in session.protect(stream_images_from_disk(evidence)):
            record = extract(record)  # menambahkan record["features"]
            # Modul 4 (Detect) disambungkan di sini.
            on_image(record)
        on_stage("hash_akhir")

    # Modul 5 (Report) disambungkan di sini, setelah bukti diverifikasi.
    return session
