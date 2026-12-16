"""Penggabungan modul 1-5. Tidak ada kode tampilan di file ini.

Tampilan (folder cli/) memantau proses lewat dua fungsi opsional:
    on_stage(nama)    dipanggil saat tahap baru dimulai
    on_image(record)  dipanggil setelah satu gambar selesai diproses
"""

import csv
import os

from modules.collect.collect import stream_images_from_disk
from modules.extract import extract
from modules.detect import DenStream, analyze_stego
from modules.protect import ProtectSession

# Ubah False menjadi True setelah modulnya disambungkan di run_pipeline().
MODULES = [
    ("Collect", True),
    ("Protect", True),
    ("Extract", True),
    ("Detect", True),
    ("Report", False),
]


def _write_suspects_csv(records, output_path, evidence, log_path):
    output = os.path.abspath(output_path)
    for protected_path in (evidence, log_path):
        same_path = (
            os.path.normcase(output) == os.path.normcase(os.path.abspath(protected_path))
        )
        same_file = (
            os.path.exists(output)
            and os.path.exists(protected_path)
            and os.path.samefile(output, protected_path)
        )
        if same_path or same_file:
            raise ValueError("Path suspects.csv tidak boleh sama dengan bukti atau custody log.")

    fields = (
        "file_path", "sha256", "cluster_id", "anomaly_score",
        "feature_mean", "feature_variance", "feature_skewness", "feature_kurtosis",
        "chi_square_p_value", "chi_square_flag", "rs_flag", "stego_suspected",
        "stego_test_supported", "stego_test_error",
    )
    os.makedirs(os.path.dirname(output), exist_ok=True)
    with open(output, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for record in records:
            features = record.get("features") or [None] * 4
            writer.writerow({
                "file_path": record.get("file_path"),
                "sha256": record.get("sha256"),
                "cluster_id": record.get("cluster_id"),
                "anomaly_score": record.get("anomaly_score"),
                "feature_mean": features[0],
                "feature_variance": features[1],
                "feature_skewness": features[2],
                "feature_kurtosis": features[3],
                "chi_square_p_value": record.get("chi_square_p_value"),
                "chi_square_flag": record.get("chi_square_flag"),
                "rs_flag": record.get("rs_flag"),
                "stego_suspected": record.get("stego_suspected"),
                "stego_test_supported": record.get("stego_test_supported"),
                "stego_test_error": record.get("stego_test_error"),
            })


def run_pipeline(
    evidence,
    log_path,
    examiner,
    on_stage=None,
    on_image=None,
    suspects_path="output/suspects.csv",
):
    """Proses satu disk image dan kembalikan ProtectSession yang sudah selesai."""
    on_stage = on_stage or (lambda name: None)
    on_image = on_image or (lambda record: None)
    detector = DenStream()
    suspects = []
    detection_started = False

    on_stage("hash_awal")
    with ProtectSession(evidence, log_path, examiner) as session:
        on_stage("gambar")
        for record in session.protect(stream_images_from_disk(evidence)):
            record = extract(record)  # menambahkan record["features"]
            if not detection_started:
                on_stage("detect")
                detection_started = True
            record = detector.process(record)
            if record["is_outlier"]:
                record.update(analyze_stego(record))
                suspects.append({
                    key: value for key, value in record.items()
                    if key != "image_bytes"
                })
            on_image(record)
        on_stage("hash_akhir")

    _write_suspects_csv(suspects, suspects_path, evidence, log_path)
    return session
