"""Penggabungan semua modul. Tidak ada kode tampilan di file ini.

Alur untuk setiap gambar, satu per satu:
    Collect  ambil gambar dari disk image
    Protect  hitung SHA-256 dan catat di custody log
    Extract  ukur empat statistik tepi
    Detect   kelompokkan dengan DenStream, lalu uji chi-square dan RS
    Report   coba baca pesannya; suspects.csv dan report.html ditulis di akhir

Hash disk image dihitung sebelum gambar pertama dan sesudah gambar terakhir.

Tampilan (folder cli/) memantau proses lewat dua fungsi opsional:
    on_stage(nama)    dipanggil saat tahap baru dimulai
    on_image(record)  dipanggil setelah satu gambar selesai diproses
"""

import csv
import os

from modules.collect.collect import stream_images_from_disk
from modules.extract import FEATURE_NAMES, extract
from modules.detect import DenStream, analyze_stego
from modules.protect import ProtectSession
from modules.report import is_finding, make_thumbnail, rank, read_message, write_report

MAX_THUMBNAILS = 200  # batas gambar kecil di laporan, supaya RAM dan ukuran file wajar

# Kolom suspects.csv. Waktu dari disk FAT adalah jam lokal, zona waktunya tidak tercatat.
# Dibaca oleh tahap laporan, jadi nama kolomnya jangan diubah tanpa kesepakatan tim.
SUSPECT_FIELDS = (
    "file_path", "partition", "inode", "detected_format", "size_bytes", "mtime_utc", "sha256",
    "stego_suspected", "selected_by", "rs_rate", "rs_flag", "chi_square_p_value",
    "chi_square_flag", "stego_test_supported", "stego_test_error",
    "is_outlier", "cluster_id", "anomaly_score",
    "message_tool", "message_method", "message_text",
    *(f"feature_{name}" for name in FEATURE_NAMES),
)


def _check_output(output_path, protected_paths):
    """Hasil tidak boleh menimpa bukti, custody log, atau hasil lain."""
    output = os.path.abspath(output_path)
    for protected_path in protected_paths:
        same_path = (
            os.path.normcase(output) == os.path.normcase(os.path.abspath(protected_path))
        )
        same_file = (
            os.path.exists(output)
            and os.path.exists(protected_path)
            and os.path.samefile(output, protected_path)
        )
        if same_path or same_file:
            raise ValueError(f"Path hasil sudah dipakai bukti, log, atau hasil lain: {output_path}")


def _csv_text(value):
    """Teks dari bukti yang diawali = + - @ bisa dijalankan Excel sebagai rumus."""
    return "'" + value if isinstance(value, str) and value[:1] in tuple("=+-@\t\r") else value


def _write_suspects_csv(records, output_path):
    output = os.path.abspath(output_path)
    os.makedirs(os.path.dirname(output), exist_ok=True)
    with open(output, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=SUSPECT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        # Ranking: pesan terbaca dulu, lalu indikasi stego, lalu perkiraan isi terbesar.
        for record in rank(records):
            features = record.get("features") or [None] * len(FEATURE_NAMES)
            named = {f"feature_{name}": value for name, value in zip(FEATURE_NAMES, features)}
            row = {**record, **named}
            writer.writerow({key: _csv_text(value) for key, value in row.items()})


def run_pipeline(
    evidence,
    log_path,
    examiner,
    on_stage=None,
    on_image=None,
    suspects_path="output/suspects.csv",
    outliers_only=False,
    report_path=None,
):
    """Proses satu disk image dan kembalikan ProtectSession yang sudah selesai.

    Uji stego dijalankan pada outlier DenStream sesuai slide. Gambar lain juga diuji
    sebagai pemeriksaan tambahan (selected_by = "tambahan"), kecuali outliers_only=True.
    report.html hanya ditulis jika report_path diisi.
    """
    # Jika tidak ada tampilan yang memantau, pakai fungsi kosong.
    on_stage = on_stage or (lambda name: None)
    on_image = on_image or (lambda record: None)
    # Satu DenStream untuk semua gambar, karena klasternya terus diperbarui.
    detector = DenStream()
    results = []  # semua gambar, tanpa isinya
    waiting = []  # gambar pemanasan DenStream, paling banyak 8
    detection_started = False
    thumbnails = 0

    # Diperiksa sebelum mulai, supaya salah path tidak baru ketahuan di akhir.
    _check_output(suspects_path, (evidence, log_path))
    if report_path:
        _check_output(report_path, (evidence, log_path, suspects_path))

    def finish_image(record):
        """Uji stego, coba baca pesannya, simpan hasilnya, lalu kabari tampilan."""
        nonlocal thumbnails
        # Mencatat alasan gambar ini diuji, supaya hasil outlier dan tambahan terpisah.
        record["selected_by"] = "outlier" if record["is_outlier"] else "tambahan"
        if record["is_outlier"] or not outliers_only:
            record.update(analyze_stego(record))
            # Dicoba juga pada gambar yang lolos uji statistik, karena pesan pendek
            # sering tidak terlihat oleh chi-square dan RS.
            record.update(read_message(record))
        # Isi gambar tidak disimpan. Temuan hanya menyimpan versi kecilnya untuk laporan.
        result = {key: value for key, value in record.items() if key != "image_bytes"}
        if report_path and is_finding(record) and thumbnails < MAX_THUMBNAILS:
            result["thumbnail"] = make_thumbnail(record["image_bytes"])
            thumbnails += 1
        results.append(result)
        on_image(record)

    def finish_warmup():
        """Gambar pemanasan baru mendapat status setelah klaster awal terbentuk."""
        for status in detector.take_warmup_results():
            finish_image({**waiting.pop(0), **status})

    on_stage("hash_awal")
    # Semua analisis di dalam blok ini, supaya hash akhir mencakup seluruh proses.
    with ProtectSession(evidence, log_path, examiner) as session:
        on_stage("gambar")
        # Collect di dalam Protect: tidak ada gambar yang dianalisis sebelum dicatat.
        for record in session.protect(stream_images_from_disk(evidence)):
            record = extract(record)  # menambahkan record["features"]
            if not detection_started:
                on_stage("detect")
                detection_started = True
            # Menambahkan status klaster: normal, outlier, atau masih pemanasan.
            record = detector.process(record)
            if record["detection_status"] == "warmup":
                # DenStream perlu beberapa gambar dulu untuk mengenali pola yang normal.
                waiting.append(record)
                finish_warmup()
            else:
                finish_image(record)
        detector.finish()  # jika gambarnya lebih sedikit dari jendela pemanasan
        finish_warmup()
        on_stage("hash_akhir")

    # Baru ditulis setelah bukti terbukti tidak berubah.
    on_stage("laporan")
    # suspects.csv memuat temuan dan outlier; report.html memuat semua gambar.
    _write_suspects_csv([r for r in results if r["is_outlier"] or is_finding(r)], suspects_path)
    if report_path:
        write_report(results, report_path, log_path, session.run_id, outliers_only)
    return session
