"""Layar untuk tiap perintah. Setiap fungsi mengembalikan exit code (0 = sukses)."""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
from collections import Counter
from contextlib import redirect_stdout

from rich.table import Table
from rich.text import Text

from modules.protect import CustodyLogError, EvidenceChangedError, ProtectSession, verify_log
from modules.collect.collect import stream_images_from_disk
from pipeline import MODULES, run_pipeline

from .theme import ACCENT, BAD, LIGHT, OK, WARN, bar_chart, box, console, safe, short

MAX_ROWS = 15  # batas baris tabel agar layar tidak penuh
STAGES = {
    "hash_awal": "Menghitung hash awal bukti",
    "gambar": "Memproses gambar",
    "detect": "Mengelompokkan gambar",
    "hash_akhir": "Menghitung hash akhir bukti",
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
)


class MessageFilter:
    """Menampung print() dari modul agar tidak merusak tampilan.

    Pesan kegagalan disimpan untuk ditampilkan; info debug biasa dibuang.
    """

    def __init__(self):
        self.warnings = []
        self._buffer = ""

    def write(self, text):
        self._buffer += text
        *lines, self._buffer = self._buffer.split("\n")
        for line in lines:
            if any(word in line for word in ("WARN", "ERROR", "Gagal", "dilewati")):
                self.warnings.append(line)
        return len(text)

    def flush(self):
        pass


def module_status():
    line = Text()
    for number, (name, ready) in enumerate(MODULES, start=1):
        line.append("✔ " if ready else "○ ", style=OK if ready else "dim")
        line.append(f"{number} {name}   ", style="bold" if ready else "dim")
    return line


def image_table(records):
    # Yang paling mencurigakan ditampilkan lebih dulu.
    rows = sorted(records, key=lambda record: (
        not record["stego_suspected"], not record["is_outlier"],
        not record["extension_mismatch"]))
    table = Table(border_style="dim", header_style="bold")
    table.add_column("Format")
    table.add_column("SHA-256", style="dim")
    for name in ("Mean", "Variance", "Skew", "Kurt"):
        table.add_column(name, justify="right")
    table.add_column("Klaster")
    table.add_column("File", overflow="fold")
    for record in rows[:MAX_ROWS]:
        name = Text(safe(record["file_path"]))
        if record["extension_mismatch"]:
            name.append("  ⚠ ekstensi tidak cocok", style=WARN)
        if record["stego_suspected"]:
            name.append(f"  ✘ indikasi stego, RS {record['rs_rate'] or 0:.0%}", style=BAD)
        features = record["features"]
        numbers = [f"{value:,.2f}" for value in features] if features else ["-"] * 4
        status = record["detection_status"]
        label, color = CLUSTER_STATUS.get(status, (safe(status), "dim"))
        table.add_row(record["detected_format"], short(record["sha256"]), *numbers,
                      Text(label, style=color), name)
    console.print(table)
    if len(rows) > MAX_ROWS:
        console.print(f"  … dan {len(rows) - MAX_ROWS} gambar lain, lengkapnya di custody log",
                      style="dim")


def detection_summary(records, suspects_path):
    """Ringkasan Modul 4, termasuk gambar yang TIDAK diuji."""
    def count(group):
        tested = [record for record in group if record["stego_test_supported"]]
        suspected = [record for record in tested if record["stego_suspected"]]
        return len(group), len(tested), len(suspected)

    table = Table(border_style="dim", header_style="bold")
    table.add_column("Sumber")
    for column in ("Gambar", "Diuji chi² dan RS", "Indikasi stego"):
        table.add_column(column, justify="right")
    outliers = count([record for record in records if record["is_outlier"]])
    others = count([record for record in records if not record["is_outlier"]])
    for label, (total, tested, suspected) in (
            ("Outlier DenStream", outliers), ("Pemeriksaan tambahan", others)):
        table.add_row(label, str(total), str(tested),
                      Text(str(suspected), style=f"bold {BAD}" if suspected else ""))
    console.print(table)

    suspected = outliers[2] + others[2]
    untested = len(records) - outliers[1] - others[1]
    text = Text.assemble(
        (f"{suspected} gambar perlu diperiksa lebih lanjut\n", "bold"),
        ("Indikasi bukan bukti pasti. Daftar: ", "dim"), safe(suspects_path))
    if untested:
        text.append(f"\n⚠ {untested} gambar belum diuji stego", style=WARN)
    console.print(box(text, WARN if suspected else ACCENT, "Modul 4: Detect"))


def run(evidence, log_path, examiner, suspects_path="output/suspects.csv", outliers_only=False):
    console.print(module_status())
    console.print()
    console.print(Text.assemble(("Bukti      ", "dim"), safe(evidence)))
    console.print(Text.assemble(("Pemeriksa  ", "dim"), safe(examiner)))
    console.print()

    records = []
    messages = MessageFilter()
    with console.status("Menyiapkan…", spinner_style=ACCENT) as status:
        def on_stage(name):
            status.update(STAGES.get(name, name) + "…")

        def on_image(record):
            # .get(): hasil uji stego hanya ada pada gambar outlier.
            records.append({key: record.get(key) for key in DISPLAY_FIELDS})
            status.update(Text(f"Memproses gambar… {len(records)}  {safe(record['file_path'])}"))

        try:
            with redirect_stdout(messages):
                session = run_pipeline(evidence, log_path, examiner, on_stage, on_image,
                                       suspects_path=suspects_path,
                                       outliers_only=outliers_only)
            error = None
        except EvidenceChangedError as err:
            error = ("BUKTI BERUBAH", str(err))
        except CustodyLogError as err:
            error = ("CUSTODY LOG DITOLAK", f"{err}\nSimpan log itu apa adanya, "
                     "lalu pakai log baru dengan --log.")
        except Exception as err:  # bukti dari tim lain bisa rusak dengan banyak cara
            error = ("PROSES GAGAL", f"{type(err).__name__}: {err}")

    if records:
        image_table(records)
        console.print()
        console.print(bar_chart("Format gambar", Counter(r["detected_format"] for r in records)))
    failed = [record for record in records if record["features"] is None]
    for record in failed[:MAX_ROWS]:
        console.print(Text(f"⚠ Fitur tidak dihitung: {safe(record['file_path'])} "
                           f"({safe(record['extract_error'])})", style=WARN))
    if len(failed) > MAX_ROWS:
        console.print(f"⚠ … dan {len(failed) - MAX_ROWS} gambar lain", style=WARN)
    for warning in messages.warnings:
        console.print(Text("⚠ " + safe(warning), style=WARN))
    if error:
        console.print(box("\n".join(safe(line) for line in error[1].split("\n")),
                          BAD, f"✘ {error[0]}"))
        return 1
    if not records:
        console.print("⚠ Tidak ada gambar ditemukan. Periksa isi dan format disk image.",
                      style=WARN)

    if records:
        detection_summary(records, suspects_path)
    console.print(box(Text.assemble(
        "SHA-256 awal dan akhir sama\n",
        ("Gambar di-hash  ", "dim"), f"{session.images_hashed}\n",
        ("Fitur dihitung  ", "dim"), f"{len(records) - len(failed)}\n",
        ("Custody log     ", "dim"), f"{safe(session.log_path)}\n",
        ("Head hash       ", "dim"), session.head_hash,
    ), OK, "✔ BUKTI TIDAK BERUBAH"))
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
        console.print(box(f"Perlu disk image raw untuk latihan: {safe(evidence)}",
                          BAD, "✘ SIMULASI GAGAL"))
        return 1

    with tempfile.TemporaryDirectory() as folder:
        copy = os.path.join(folder, "salinan.raw")
        log_path = os.path.join(folder, "custody.jsonl")
        shutil.copyfile(evidence, copy)

        console.print(Text("Skenario 1: custody log dipalsukan", style=f"bold {ACCENT}"))
        with redirect_stdout(MessageFilter()):
            run_pipeline(copy, log_path, "simulasi",
                         suspects_path=os.path.join(folder, "suspects.csv"))
        with open(log_path, encoding="utf-8") as log_file:
            lines = log_file.readlines()
        entry = json.loads(lines[1])
        console.print(f"  Entri 2 diedit: size_bytes {entry.get('size_bytes')} → 1", style="dim")
        entry["size_bytes"] = 1
        lines[1] = json.dumps(entry) + "\n"
        with open(log_path, "w", encoding="utf-8") as log_file:
            log_file.writelines(lines)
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
    """Pemeriksaan kesiapan sebelum demo."""
    def installed(name):
        return importlib.util.find_spec(name) is not None

    checks = [
        ("Python 3.8 atau lebih baru", sys.version_info >= (3, 8), True),
        ("pytsk3 (membaca disk image)", installed("pytsk3"), True),
        ("pyewf (membaca E01)", installed("pyewf"), True),
        ("numpy dan Pillow (Modul 3)", installed("numpy") and installed("PIL"), True),
        (f"File bukti: {safe(evidence)}", os.path.isfile(evidence), True),
        ("zsteg (untuk Modul 5)", shutil.which("zsteg") is not None, False),
    ]
    for label, passed, required in checks:
        mark, color = ("✔", OK) if passed else ("✘", BAD) if required else ("○", WARN)
        note = "" if passed else "  belum ada" if required else "  belum ada, belum diperlukan"
        console.print(Text.assemble((f"  {mark} ", color), label, (note, color)))
    console.print()
    console.print(module_status())
    return 0 if all(passed for _, passed, required in checks if required) else 1
