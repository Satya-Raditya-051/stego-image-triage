"""Peragaan Modul 3 (Extract): memperlihatkan tiap langkah pengukuran tepi."""

import os
import re
from contextlib import redirect_stdout

import numpy as np
from PIL import Image
from rich.table import Table
from rich.text import Text

from modules.collect.collect import stream_images_from_disk
from modules.extract import (
    FEATURE_NAMES, ExtractError, compute_steps, load_gray, statistics, to_gray,
)

from .theme import ACCENT, BAD, LIGHT, OK, WARN, box, console, safe

OUTPUT_FOLDER = "output/extract"


def fill_lsb(pixels, seed=1):
    """Ganti semua bit terakhir dengan bit acak, seperti pesan terenkripsi berukuran penuh."""
    bits = np.random.default_rng(seed).integers(0, 2, pixels.shape, dtype=np.uint8)
    # & 254 mengosongkan bit terakhir, | bits mengisinya. Nilai piksel berubah paling banyak 1.
    return (pixels & 254) | bits


def heading(text):
    """Judul bagian."""
    console.print()
    console.print(Text(text, style=f"bold {ACCENT}"))


def find_image(evidence, wanted):
    """Ambil satu gambar: yang diminta, atau PNG/BMP pertama yang bisa diproses."""
    for record in stream_images_from_disk(evidence):
        # Lewati sampai menemukan gambar yang dicari.
        if wanted and record["file_path"] != wanted:
            continue
        if not wanted and record["detected_format"] not in ("PNG", "BMP"):
            continue
        try:
            return record, compute_steps(load_gray(record["image_bytes"]))
        except ExtractError:
            if wanted:
                raise
    raise ExtractError("tidak ada gambar yang cocok di disk image")


def slide_example():
    """Contoh kecil yang bisa dihitung dengan tangan, untuk membuktikan Sobel-nya benar.

    Gx = (200 + 2x200 + 200) - (50 + 2x50 + 50) = 600, Gy = 0.
    """
    heading("Contoh perhitungan: Sobel pada satu patch 3×3")
    patch = np.array([[50, 50, 200]] * 3, dtype=np.float32)
    strength = compute_steps(patch).gradient[0, 0]
    for row in patch.astype(int):
        console.print("   " + " ".join(f"{value:>4}" for value in row), style="dim")
    console.print(Text.assemble("   Hasil program: ", (f"G = {strength:.0f}", f"bold {LIGHT}"),
                                ", hitungan manual: √(600² + 0²) = 600"))


def step_table(steps, features):
    """Ringkasan hasil langkah 1 sampai 5 pada satu gambar."""
    table = Table(border_style="dim", header_style="bold")
    table.add_column("Langkah", style=ACCENT)
    table.add_column("Yang dilakukan")
    table.add_column("Hasil")
    height, width = steps.gray.shape
    table.add_row("1 Grayscale", "Warna menjadi kecerahan", f"{width} × {height} piksel")
    table.add_row("2 Sobel", "Ukur kekuatan tepi", f"G terbesar {steps.gradient.max():.0f}")
    table.add_row("3 Edge mask", "Ambil 10% tepi terkuat",
                  f"{steps.mask.sum():,} dari {steps.mask.size:,} piksel")
    table.add_row("4 Residual", "4 × piksel − 4 tetangga",
                  f"{steps.residual.min():.0f} sampai {steps.residual.max():.0f}")
    table.add_row("5 Statistik", "Ringkas menjadi 4 angka",
                  "[" + ", ".join(f"{value:.2f}" for value in features) + "]")
    console.print(table)


def save_steps(record, steps):
    """Simpan gambar tiap langkah agar bisa dibuka saat demo atau dipakai di laporan."""
    os.makedirs(OUTPUT_FOLDER, exist_ok=True)
    # Nama file dari bukti bisa berisi karakter berbahaya, jadi diganti garis bawah.
    name = re.sub(r"[^A-Za-z0-9._-]", "_", record["file_path"].strip("/"))
    # Kembalikan nilai residual ke posisi pikselnya supaya bisa dilihat sebagai gambar.
    residual = np.zeros(steps.mask.shape, dtype=np.float32)
    residual[steps.mask] = steps.residual
    # Skala warnanya dibatasi pada persentil 99 agar detailnya terlihat.
    limit = max(float(np.percentile(np.abs(steps.residual), 99)), 1.0)
    pictures = {
        "1_grayscale": steps.gray,
        "2_sobel": steps.gradient / max(float(steps.gradient.max()), 1.0) * 255,
        "3_mask": steps.mask * 255,
        # Abu-abu = 0, lebih terang = positif, lebih gelap = negatif.
        "4_residual": 128 + residual / limit * 127,
    }
    for step, pixels in pictures.items():
        Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8)).save(
            os.path.join(OUTPUT_FOLDER, f"{name}_{step}.png"))


def comparison(clean, stego):
    """Keempat statistik sebelum dan sesudah pesan disisipkan."""
    table = Table(border_style="dim", header_style="bold")
    for column in ("Statistik", "Bersih", "Dengan pesan", "Perubahan"):
        table.add_column(column, justify="left" if column == "Statistik" else "right")
    for name, before, after in zip(FEATURE_NAMES, clean, stego):
        change = f"{(after - before) / abs(before) * 100:+.2f}%" if abs(before) > 1e-9 else "-"
        table.add_row(name, f"{before:.4f}", f"{after:.4f}", change)
    console.print(table)


def histogram(title, residual, color):
    """Sebaran residual dari -3 sampai +3, seperti grafik di slide."""
    text = Text(f"  {title}\n", style="bold")
    rounded = np.rint(residual)
    for value in range(-3, 4):
        share = float((rounded == value).mean())
        text.append(f"  {value:+d}  " if value else "   0  ", style="dim not bold")
        text.append("█" * round(share * 40), style=f"{color} not bold")
        text.append(f" {share:.0%}\n", style="not bold")
    return text


def why_it_changes():
    """Gambar bersih: residual menumpuk di 0. Setelah disisipi pesan: menyebar."""
    heading("Kenapa pesan tersembunyi mengubah angkanya (gambar buatan yang sangat halus)")
    # Gradasi yang naik 1 tiap piksel, jadi residual bersihnya hampir semuanya 0.
    ramp = np.add.outer(np.arange(120), np.arange(120)).astype(np.uint8) + 5
    dots = np.random.default_rng(3).random(ramp.shape) < 0.01  # sedikit noise kamera
    clean_pixels = ramp + dots.astype(np.uint8)
    clean = compute_steps(to_gray(clean_pixels)).residual
    stego = compute_steps(to_gray(fill_lsb(clean_pixels))).residual
    grid = Table.grid(padding=(0, 6, 0, 0))
    grid.add_row(histogram("Bersih", clean, ACCENT), histogram("Dengan pesan", stego, WARN))
    console.print(grid)
    console.print("  Batang = porsi residual bernilai -3 sampai +3, sisanya di luar rentang ini",
                  style="dim")
    comparison(statistics(clean), statistics(stego))


def explain(evidence, wanted=None):
    """Layar lengkap peragaan. Bukti hanya dibaca, hasilnya ditulis ke output/extract/."""
    class Silent:
        """Membuang print() dari Modul 1 selama peragaan."""
        write = staticmethod(len)
        flush = staticmethod(lambda: None)

    try:
        # Pesan debug dari Modul 1 tidak ditampilkan di layar ini.
        with redirect_stdout(Silent()):
            record, steps = find_image(evidence, wanted)
    except (ExtractError, OSError) as err:
        console.print(box(safe(err), BAD, "✘ PERAGAAN GAGAL"))
        return 1

    slide_example()

    heading(f"Lima langkah pada {safe(record['file_path'])}")
    features = statistics(steps.residual)
    step_table(steps, features)
    save_steps(record, steps)
    console.print(f"  Gambar tiap langkah disimpan di {OUTPUT_FOLDER}/", style="dim")

    why_it_changes()

    heading(f"Perubahan yang sama pada {safe(record['file_path'])} (versi grayscale)")
    # Pesan disisipkan ke salinan di memori, bukti tidak disentuh.
    gray_pixels = np.rint(steps.gray).astype(np.uint8)
    comparison(statistics(compute_steps(to_gray(gray_pixels)).residual),
               statistics(compute_steps(to_gray(fill_lsb(gray_pixels))).residual))
    console.print()
    console.print(box("Pada gambar halus perubahannya besar. Pada foto dengan tepi kuat,\n"
                      "perubahannya kecil. Karena itu gambar diuji lagi dengan chi-square\n"
                      "dan RS analysis. Peragaan ini tidak dicatat di custody log.", OK, "Kesimpulan"))
    return 0
