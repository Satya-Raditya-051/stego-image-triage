"""Layar untuk tiap perintah. Setiap fungsi mengembalikan exit code (0 = sukses)."""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import redirect_stdout

from rich.table import Table
from rich.text import Text

from modules.protect import CustodyLogError, EvidenceChangedError, ProtectSession, verify_log
from modules.collect.collect import stream_images_from_disk
from modules.report import MESSAGE_FIELDS, find_zsteg, is_finding, rank
from pipeline import run_pipeline

from .theme import ACCENT, BAD, LIGHT, OK, WARN, bar_chart, box, console, safe, short

MAX_ROWS = 10  # batas baris tabel agar layar tidak penuh
MAX_MESSAGE = 80  # huruf pesan yang ditampilkan di layar
# Teks yang tampil di samping animasi untuk setiap tahap di pipeline.py.
STAGES = {
    "hash_awal": "Menghitung hash awal bukti",
    "gambar": "Memproses gambar",
    "detect": "Mengelompokkan gambar",
    "hash_akhir": "Menghitung hash akhir bukti",
    "laporan": "Menulis laporan",
}
# Arti detection_status dari Modul 4: (teks, warna)
CLUSTER_STATUS = {
    "inlier": ("normal", OK),
    "outlier": ("OUTLIER", WARN),
    "cluster_promoted": ("klaster baru", LIGHT),
    "skipped": ("dilewati", "dim"),
}
# Data yang dipakai tampilan. image_bytes tidak disimpan supaya RAM tetap kecil.
DISPLAY_FIELDS = (
    "file_path", "detected_format", "extension_mismatch", "sha256", "features", "extract_error",
    "detection_status", "is_outlier", "stego_suspected", "stego_test_supported", "rs_rate",
    "chi_square_p_value", "stego_test_error", *MESSAGE_FIELDS,
)


class MessageFilter:
    """Menampung print() dari modul agar tidak merusak tampilan.

    Pesan kegagalan disimpan untuk ditampilkan; info debug biasa dibuang.
    """

    def __init__(self):
        self.warnings = []
        self._buffer = ""

    def write(self, text):
        # print() bisa mengirim teks sepotong-sepotong, jadi dikumpulkan sampai satu baris utuh.
        self._buffer += text
        *lines, self._buffer = self._buffer.split("\n")
        for line in lines:
            if any(word in line for word in ("WARN", "ERROR", "Gagal", "dilewati")):
                self.warnings.append(line)
        return len(text)

    def flush(self):
        pass


def feature_table(records):
    """Hasil Modul 3 dan klaster Modul 4. Outlier ditampilkan lebih dulu."""
    rows = sorted(records, key=lambda record: (
        not record["is_outlier"], not record["extension_mismatch"]))
    table = Table(title="Statistik tepi per gambar", title_justify="left", title_style="bold",
                  border_style="dim", header_style="bold")
    table.add_column("Format")
    for name in ("Mean", "Variance", "Skewness", "Kurtosis"):
        table.add_column(name, justify="right")
    table.add_column("Klaster")
    table.add_column("File", overflow="fold")
    for record in rows[:MAX_ROWS]:
        # safe() membersihkan nama file, karena isinya ditentukan oleh pembuat bukti.
        name = Text(safe(record["file_path"]))
        if record["extension_mismatch"]:
            name.append("  ⚠ ekstensi tidak cocok", style=WARN)
        features = record["features"]
        numbers = [f"{value:,.2f}" for value in features] if features else ["-"] * 4
        status = record["detection_status"]
        label, color = CLUSTER_STATUS.get(status, (safe(status), "dim"))
        table.add_row(record["detected_format"], *numbers, Text(label, style=color), name)
    console.print(table)
    if len(rows) > MAX_ROWS:
        console.print(f"  … dan {len(rows) - MAX_ROWS} gambar lain", style="dim")


def suspect_table(suspects):
    """Temuan utama: pesan terbaca dulu, lalu perkiraan isi terbesar."""
    table = Table(title="Gambar yang perlu diperiksa lebih lanjut", title_justify="left",
                  title_style=f"bold {BAD}", border_style=BAD, header_style="bold")
    table.add_column("#", justify="right")
    table.add_column("File", overflow="fold")
    table.add_column("RS: LSB terisi", justify="right")
    table.add_column("Chi² p-value", justify="right")
    table.add_column("Dipilih oleh")
    table.add_column("Pesan")
    table.add_column("SHA-256", style="dim")
    for rank, record in enumerate(suspects[:MAX_ROWS], start=1):
        # RS = perkiraan bagian LSB yang terisi. Chi-square mendekati 1 jika LSB tampak acak.
        rate, p_value = record["rs_rate"], record["chi_square_p_value"]
        table.add_row(
            str(rank), Text(safe(record["file_path"]), style="bold"),
            "-" if rate is None else f"{rate:.0%}",
            "-" if p_value is None else f"{p_value:.3f}",
            "DenStream" if record["is_outlier"] else "uji tambahan",
            Text("terbaca", style=BAD) if record["message_text"] else Text("-", style="dim"),
            short(record["sha256"]))
    console.print(table)
    if len(suspects) > MAX_ROWS:
        console.print(f"  … dan {len(suspects) - MAX_ROWS} gambar lain di suspects.csv", style="dim")


def message_table(suspects):
    """Isi pesan yang berhasil dibaca. Versi lebih panjang ada di report.html."""
    readable = [record for record in suspects if record["message_text"]]
    if not readable:
        return
    table = Table(title="Isi pesan yang terbaca", title_justify="left",
                  title_style=f"bold {BAD}", border_style=BAD, header_style="bold")
    table.add_column("File", overflow="fold")
    table.add_column("Pesan", overflow="fold")
    table.add_column("Cara baca", style="dim")
    for record in readable[:MAX_ROWS]:
        text = " ".join(record["message_text"].split())
        table.add_row(Text(safe(record["file_path"]), style="bold"),
                      Text(safe(text[:MAX_MESSAGE] + ("…" if len(text) > MAX_MESSAGE else ""))),
                      Text(safe(record["message_method"])))
    console.print(table)
    if len(readable) > MAX_ROWS:
        console.print(f"  … dan {len(readable) - MAX_ROWS} pesan lain di laporan", style="dim")


def print_warnings(records, messages, outliers_only):
    """Semua yang tidak bisa diperiksa harus terlihat, supaya hasilnya tidak menyesatkan."""
    failed = [record for record in records if record["features"] is None]
    for record in failed[:MAX_ROWS]:
        console.print(Text(f"⚠ Statistik tepi tidak dihitung: {safe(record['file_path'])} "
                           f"({safe(record['extract_error'])})", style=WARN))
    if len(failed) > MAX_ROWS:
        console.print(f"⚠ … dan {len(failed) - MAX_ROWS} gambar lain", style=WARN)
    for message in messages:
        console.print(Text("⚠ " + re.sub(r"^(\[[A-Z]+\])+ *", "", safe(message)), style=WARN))

    untested = [record for record in records if not record["stego_test_supported"]]
    if outliers_only:
        skipped = sum(record["stego_test_supported"] is None for record in untested)
        if skipped:
            console.print(f"⚠ {skipped} gambar tidak diuji stego karena bukan outlier", style=WARN)
    reasons = Counter(record["stego_test_error"] for record in untested
                      if record["stego_test_supported"] is False)
    # Digabung per alasan, misalnya "12 gambar: format JPEG tidak didukung".
    for reason, count in reasons.items():
        console.print(Text(f"⚠ {count} gambar tidak diuji stego: {safe(reason)}", style=WARN))


def summary(records, suspects, session):
    """Satu baris hasil untuk tiap modul yang baru saja dijalankan."""
    total = len(records)
    features = sum(record["features"] is not None for record in records)
    outliers = sum(bool(record["is_outlier"]) for record in records)
    tested = sum(bool(record["stego_test_supported"]) for record in records)
    for name, result in (
        ("Collect", f"{total} gambar dibaca dari disk image"),
        ("Protect", f"{session.images_hashed} hash SHA-256 dicatat di custody log"),
        ("Extract", f"{features} gambar diukur statistik tepinya"),
        ("Detect", f"{outliers} outlier, {tested} diuji chi² dan RS, "
                   f"{sum(bool(r['stego_suspected']) for r in records)} indikasi pesan"),
        ("Report", f"{len(suspects)} temuan, "
                   f"{sum(bool(r['message_text']) for r in suspects)} pesan terbaca"),
    ):
        console.print(Text.assemble(("✔ ", OK), (f"{name:<9}", f"bold {ACCENT}"), result))


def run(evidence, log_path, examiner, suspects_path="output/suspects.csv", outliers_only=False,
        report_path="output/report.html"):
    """Layar utama: jalankan pipeline, lalu tampilkan hasilnya."""
    console.print(Text.assemble(("Bukti      ", "dim"), safe(evidence)))
    console.print(Text.assemble(("Pemeriksa  ", "dim"), safe(examiner)))
    console.print()

    records = []
    messages = MessageFilter()
    with console.status("Menyiapkan…", spinner_style=ACCENT) as status:
        def on_stage(name):
            status.update(STAGES.get(name, name) + "…")

        def on_image(record):
            # .get(): dengan --outliers-only, hasil uji stego hanya ada pada outlier.
            records.append({key: record.get(key) for key in DISPLAY_FIELDS})
            status.update(Text(f"Memproses gambar… {len(records)}  {safe(record['file_path'])}"))

        try:
            # Selama pipeline berjalan, print() dari modul ditampung oleh MessageFilter.
            with redirect_stdout(messages):
                session = run_pipeline(evidence, log_path, examiner, on_stage, on_image,
                                       suspects_path=suspects_path,
                                       outliers_only=outliers_only,
                                       report_path=report_path)
            error = None
        except EvidenceChangedError as err:
            error = ("BUKTI BERUBAH", str(err))
        except CustodyLogError as err:
            error = ("CUSTODY LOG DITOLAK", f"{err}\nSimpan log itu apa adanya, "
                     "lalu pakai log baru dengan --log.")
        except Exception as err:  # bukti dari tim lain bisa rusak dengan banyak cara
            error = ("PROSES GAGAL", f"{type(err).__name__}: {err}")

    # Urutannya dari rincian ke kesimpulan, karena bagian akhir yang terlihat di layar.
    if records:
        feature_table(records)
        console.print()
        console.print(bar_chart("Format gambar", Counter(r["detected_format"] for r in records)))
    print_warnings(records, messages.warnings, outliers_only)
    if error:
        console.print(box("\n".join(safe(line) for line in error[1].split("\n")),
                          BAD, f"✘ {error[0]}"))
        return 1
    if not records:
        console.print("⚠ Tidak ada gambar ditemukan. Periksa isi dan format disk image.",
                      style=WARN)

    # Peringkatnya sama dengan suspects.csv dan report.html.
    suspects = rank(record for record in records if is_finding(record))
    console.print()
    summary(records, suspects, session)
    console.print()
    if suspects:
        suspect_table(suspects)
        if any(not record["message_text"] for record in suspects):
            console.print("  Tanpa pesan terbaca, temuan masih berupa indikasi statistik.",
                          style="dim")
        console.print()
        message_table(suspects)
    elif records:
        console.print(box("Tidak ada indikasi pesan pada gambar yang diuji.", title="Hasil"))
    console.print()
    console.print(box(Text.assemble(
        "SHA-256 disk image sebelum dan sesudah proses sama\n",
        ("Custody log  ", "dim"), f"{safe(session.log_path)}\n",
        ("Temuan       ", "dim"), f"{safe(os.path.abspath(suspects_path))}\n",
        ("Laporan      ", "dim"), f"{safe(os.path.abspath(report_path))}\n",
        ("Head hash    ", "dim"), session.head_hash,
    ), OK, "✔ BUKTI TIDAK BERUBAH"))
    return 0


def open_report(report_path):
    """Buka report.html di browser. Di WSL yang dipakai adalah browser Windows."""
    path = os.path.abspath(report_path)
    if not os.path.isfile(path):
        console.print(box(f"{safe(path)}\nJalankan pemeriksaan dulu: python main.py run <bukti>",
                          BAD, "✘ LAPORAN BELUM ADA"))
        return 1
    try:
        if shutil.which("wslpath") and shutil.which("explorer.exe"):
            windows_path = subprocess.run(["wslpath", "-w", path], capture_output=True,
                                          text=True, check=True).stdout.strip()
            # explorer.exe selalu mengembalikan kode 1, walaupun berhasil.
            subprocess.run(["explorer.exe", windows_path], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False)
        else:
            subprocess.run(["xdg-open", path], check=True)
    except (OSError, subprocess.CalledProcessError):
        console.print(box(f"Buka file ini secara manual:\n{safe(path)}",
                          WARN, "⚠ BROWSER TIDAK BISA DIBUKA"))
        return 1
    console.print(Text.assemble(("✔ ", OK), "Laporan dibuka: ", safe(path)))
    return 0


def read_entries(log_path, limit):
    """Baca paling banyak `limit` entri pertama untuk ditampilkan."""
    entries = []
    with open(log_path, encoding="utf-8") as log_file:
        for line in log_file:
            if len(entries) == limit:
                break
            entries.append(json.loads(line))
    return entries


def chain_table(entries, broken=False):
    """Tabel rantai: entry_hash satu baris harus sama dengan prev_hash baris berikutnya."""
    table = Table(border_style="dim", header_style="bold")
    table.add_column("#", justify="right")
    table.add_column("Kejadian")
    table.add_column("prev_hash", style="dim")
    table.add_column("entry_hash", style=ACCENT)
    table.add_column("Keterangan", overflow="fold")
    if len(entries) > MAX_ROWS:
        table.add_row("…", f"{len(entries) - MAX_ROWS} entri", "", "", "")
    for entry in entries[-MAX_ROWS:]:
        detail = Text(safe(entry.get("file_path", "")))
        if entry["event"] == "evidence_verified":
            detail = (Text("bukti tidak berubah", style=OK) if entry["unchanged"]
                      else Text("BUKTI BERUBAH", style=BAD))
            if not entry["completed"]:
                detail.append(", proses tidak selesai", style=WARN)
        table.add_row(str(entry["seq"]), safe(entry["event"]), short(entry["prev_hash"]),
                      short(entry["entry_hash"]), detail)
    if broken:
        table.add_row(str(entries[-1]["seq"] + 1 if entries else 1), "✘ rantai putus",
                      "", "", "entri ini tidak valid", style=BAD)
    console.print(table)


def verify(log_path):
    """Periksa keutuhan custody log dan tampilkan rantainya."""
    try:
        check = verify_log(log_path)
    except OSError as err:
        console.print(box(safe(err), BAD, "✘ LOG TIDAK BISA DIBACA"))
        return 1

    entries = read_entries(log_path, check.entries)
    chain_table(entries, broken=not check.ok)
    if not check.ok:
        console.print(box(check.error, BAD, "✘ CUSTODY LOG BERMASALAH"))
        return 1
    console.print(box(Text.assemble(
        f"{check.entries} entri\n", ("Head hash  ", "dim"), check.head_hash),
        OK, "✔ CUSTODY LOG UTUH"))
    # Log utuh tidak berarti bukti aman, jadi keduanya dilaporkan terpisah.
    if any(entry["event"] == "evidence_verified" and not entry["unchanged"] for entry in entries):
        console.print(box("Log ini mencatat bukti yang berubah selama proses.",
                          BAD, "✘ PERHATIAN"))
    return 0


def simulate(evidence):
    """Dua skenario gangguan. Semuanya memakai salinan di folder sementara."""
    if not os.path.isfile(evidence) or evidence.lower().endswith(".e01"):
        console.print(box(f"Simulasi memerlukan disk image raw: {safe(evidence)}",
                          BAD, "✘ SIMULASI GAGAL"))
        return 1

    with tempfile.TemporaryDirectory() as folder:
        copy = os.path.join(folder, "salinan.raw")
        log_path = os.path.join(folder, "custody.jsonl")
        # Semua perusakan di bawah dilakukan pada salinan ini.
        shutil.copyfile(evidence, copy)

        console.print(Text("Skenario 1: custody log dipalsukan", style=f"bold {ACCENT}"))
        with redirect_stdout(MessageFilter()):
            run_pipeline(copy, log_path, "simulasi",
                         suspects_path=os.path.join(folder, "suspects.csv"))
        with open(log_path, encoding="utf-8") as log_file:
            lines = log_file.readlines()
        entry = json.loads(lines[1])
        console.print(f"  Entri 2 diedit: size_bytes {entry.get('size_bytes')} → 1", style="dim")
        # Isi diedit tetapi entry_hash dibiarkan, seperti orang yang mengedit log dengan editor.
        entry["size_bytes"] = 1
        lines[1] = json.dumps(entry) + "\n"
        with open(log_path, "w", encoding="utf-8") as log_file:
            log_file.writelines(lines)
        # verify() mengembalikan 1 jika menemukan masalah, dan itu yang diharapkan di sini.
        log_detected = verify(log_path) == 1

        console.print()
        console.print(Text("Skenario 2: bukti diubah saat diproses", style=f"bold {ACCENT}"))
        console.print("  Satu byte pada salinan bukti diubah setelah gambar pertama", style="dim")
        evidence_detected = False
        try:
            with redirect_stdout(MessageFilter()), \
                    ProtectSession(copy, os.path.join(folder, "log2.jsonl"), "simulasi") as session:
                next(session.protect(stream_images_from_disk(copy)), None)
                with open(copy, "r+b") as file:
                    first = file.read(1)
                    file.seek(0)
                    # XOR 0xFF membalik semua bit, jadi byte-nya pasti berbeda dari aslinya.
                    file.write(bytes([first[0] ^ 0xFF]))
        except EvidenceChangedError:
            evidence_detected = True
            console.print(box("Hash awal dan akhir berbeda.", BAD, "✘ BUKTI BERUBAH"))

    console.print()
    if log_detected and evidence_detected:
        console.print(box("Kedua gangguan terdeteksi. Bukti asli tidak disentuh.",
                          OK, "✔ SIMULASI BERHASIL"))
        return 0
    console.print(box("Ada gangguan yang tidak terdeteksi.", BAD, "✘ SIMULASI GAGAL"))
    return 1


def check(evidence):
    """Pemeriksaan library dan file bukti."""
    def installed(name):
        """True jika library terpasang, tanpa menjalankannya."""
        return importlib.util.find_spec(name) is not None

    checks = [
        ("Python 3.8 atau lebih baru", sys.version_info >= (3, 8)),
        ("pytsk3 untuk membaca disk image", installed("pytsk3")),
        ("pyewf untuk membaca E01", installed("pyewf")),
        ("numpy dan Pillow untuk mengolah gambar", installed("numpy") and installed("PIL")),
        (f"File bukti {safe(evidence)}", os.path.isfile(evidence)),
    ]
    for label, passed in checks:
        mark, color = ("✔", OK) if passed else ("✘", BAD)
        note = "" if passed else "  tidak ditemukan"
        console.print(Text.assemble((f"  {mark} ", color), label, (note, color)))
    # Pilihan tambahan: tanpa zsteg, pesan tetap dicoba dengan pembaca LSB bawaan.
    console.print(Text.assemble(("  ✔ ", OK), "zsteg") if find_zsteg() else Text(
        "  - zsteg tidak terpasang (opsional, pembaca LSB bawaan tetap jalan)", style="dim"))
    return 0 if all(passed for _, passed in checks) else 1
