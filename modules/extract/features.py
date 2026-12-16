"""Mengubah satu gambar menjadi empat angka: [mean, variance, skewness, kurtosis].

Urutannya mengikuti slide dosen:
    1. Grayscale   Y = 0.299 R + 0.587 G + 0.114 B
    2. Sobel       G = akar(Gx^2 + Gy^2), kekuatan tepi setiap piksel
    3. Edge mask   ambil 10 persen piksel dengan G terkuat
    4. Residual    r = 4 x piksel - jumlah 4 tetangganya, hanya di dalam mask
    5. Statistik   mean, variance, skewness, kurtosis dari r
"""

import io
import warnings
from dataclasses import dataclass

import numpy as np
from PIL import Image

FEATURE_NAMES = ("mean", "variance", "skewness", "kurtosis")
EDGE_PERCENT = 10  # "the strongest 10 percent" di slide


class ExtractError(Exception):
    """Fitur tidak bisa dihitung, misalnya karena file bukan gambar yang utuh."""


@dataclass
class Steps:
    """Hasil tiap langkah. Baris dan kolom paling tepi gambar tidak ikut dihitung."""
    gray: np.ndarray       # langkah 1, ukuran penuh
    gradient: np.ndarray   # langkah 2, lebih kecil 2 baris dan 2 kolom
    mask: np.ndarray       # langkah 3, True = piksel tepi
    residual: np.ndarray   # langkah 4, hanya nilai di dalam mask


def to_gray(pixels):
    """Langkah 1. Hasilnya tidak dibulatkan agar perubahan kecil tidak hilang."""
    pixels = np.asarray(pixels, dtype=np.float32)
    if pixels.ndim == 2:  # gambar sudah grayscale
        return pixels
    return 0.299 * pixels[..., 0] + 0.587 * pixels[..., 1] + 0.114 * pixels[..., 2]


def load_gray(image_bytes):
    """Buka gambar dari memori, tanpa menulis file apa pun."""
    try:
        with warnings.catch_warnings():
            # Gambar berukuran tidak wajar ditolak, bukan hanya diperingatkan.
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(image_bytes)) as image:
                if image.mode.startswith("I;16"):  # PNG 16-bit: skala ke 0-255
                    return np.asarray(image, dtype=np.float32) / 257
                return to_gray(image.convert("L" if image.mode in ("1", "L", "LA") else "RGB"))
    except Exception as err:  # Pillow memakai banyak jenis error untuk file rusak
        raise ExtractError(f"gambar tidak bisa dibuka: {err}") from err


def sobel(gray):
    """Langkah 2. Setiap irisan array mewakili satu tetangga dari semua piksel sekaligus."""
    top_left, top, top_right = gray[:-2, :-2], gray[:-2, 1:-1], gray[:-2, 2:]
    left, right = gray[1:-1, :-2], gray[1:-1, 2:]
    bottom_left, bottom, bottom_right = gray[2:, :-2], gray[2:, 1:-1], gray[2:, 2:]

    gx = (top_right + 2 * right + bottom_right) - (top_left + 2 * left + bottom_left)
    gy = (bottom_left + 2 * bottom + bottom_right) - (top_left + 2 * top + top_right)
    return np.sqrt(gx ** 2 + gy ** 2)


def edge_mask(gradient):
    """Langkah 3. Piksel datar (G = 0) tidak pernah dianggap tepi."""
    threshold = np.percentile(gradient, 100 - EDGE_PERCENT)
    return (gradient >= threshold) & (gradient > 0)


def high_pass(gray):
    """Langkah 4. 4 x piksel dikurangi tetangga atas, bawah, kiri, dan kanan."""
    return (4 * gray[1:-1, 1:-1]
            - gray[:-2, 1:-1] - gray[2:, 1:-1] - gray[1:-1, :-2] - gray[1:-1, 2:])


def statistics(residual):
    """Langkah 5. Rumus populasi (dibagi n), kurtosis tidak dikurangi 3."""
    r = residual.astype(np.float64)
    mean = r.mean()
    variance = ((r - mean) ** 2).mean()
    if variance < 1e-12:  # semua residual sama, pembagian dengan sigma tidak terdefinisi
        return [float(mean), 0.0, 0.0, 0.0]
    z = (r - mean) / np.sqrt(variance)
    return [float(mean), float(variance), float((z ** 3).mean()), float((z ** 4).mean())]


def compute_steps(gray):
    """Jalankan langkah 2 sampai 4 pada gambar grayscale."""
    if min(gray.shape) < 3:
        raise ExtractError("gambar lebih kecil dari 3x3 piksel")
    gradient = sobel(gray)
    mask = edge_mask(gradient)
    if not mask.any():
        raise ExtractError("gambar polos, tidak ada tepi")
    return Steps(gray, gradient, mask, high_pass(gray)[mask])


def extract(record):
    """Tambahkan fitur ke record dari Modul 2.

    "features" berisi 4 angka sesuai urutan FEATURE_NAMES, siap untuk DenStream.
    Jika gagal, "features" bernilai None dan "extract_error" berisi alasannya,
    sehingga satu gambar rusak tidak menghentikan gambar lain.
    """
    try:
        steps = compute_steps(load_gray(record["image_bytes"]))
        return {**record, "features": statistics(steps.residual), "extract_error": None}
    except ExtractError as err:
        return {**record, "features": None, "extract_error": str(err)}
