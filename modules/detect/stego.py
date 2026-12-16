"""Spatial-domain steganalysis indicators for lossless raster images."""

import io
import math
import warnings

import numpy as np
from PIL import Image

SUPPORTED_FORMATS = {"PNG", "BMP", "NETPBM"}
CHI_SQUARE_THRESHOLD = 0.95
CHI_SQUARE_PREFIXES = (1, 2, 5, 10, 20, 50, 100)  # persen piksel dari awal gambar
MIN_PAIR_COUNT = 10  # pasangan nilai yang terlalu jarang muncul tidak dapat diuji
MIN_PAIRS = 10
RS_RATE_THRESHOLD = 0.10  # perkiraan bagian LSB yang terisi pesan
_MASK = np.array([0, 1, 1, 0], dtype=bool)


def _regularized_gamma_q(a, x):
    """Regularized upper incomplete gamma, used for chi-square p-values."""
    if a <= 0 or x < 0:
        raise ValueError("Parameter fungsi gamma tidak valid.")
    if x == 0:
        return 1.0

    factor = math.exp(-x + a * math.log(x) - math.lgamma(a))
    if x < a + 1:
        term = total = 1.0 / a
        numerator = a
        for _ in range(10000):
            numerator += 1
            term *= x / numerator
            total += term
            if abs(term) <= abs(total) * 1e-14:
                break
        return min(1.0, max(0.0, 1.0 - total * factor))

    tiny = 1e-300
    denominator = x + 1.0 - a
    c_value = 1.0 / tiny
    d_value = 1.0 / denominator
    result = d_value
    for iteration in range(1, 10000):
        coefficient = -iteration * (iteration - a)
        denominator += 2.0
        d_value = coefficient * d_value + denominator
        if abs(d_value) < tiny:
            d_value = tiny
        c_value = denominator + coefficient / c_value
        if abs(c_value) < tiny:
            c_value = tiny
        d_value = 1.0 / d_value
        multiplier = d_value * c_value
        result *= multiplier
        if abs(multiplier - 1.0) <= 1e-14:
            break
    return min(1.0, max(0.0, factor * result))


def _chi_square_p_value(samples):
    """Uji chi-square Westfeld-Pfitzmann.

    Pesan acak di LSB membuat jumlah nilai 2k dan 2k+1 hampir sama, sehingga
    p-value mendekati 1. Pada foto bersih p-value biasanya mendekati 0.
    """
    histogram = np.bincount(samples, minlength=256).astype(np.float64)
    even = histogram[0::2]
    odd = histogram[1::2]
    totals = even + odd
    active = totals >= MIN_PAIR_COUNT
    if active.sum() < MIN_PAIRS:
        return None
    statistic = float((((even[active] - odd[active]) ** 2) / totals[active]).sum())
    return _regularized_gamma_q((int(active.sum()) - 1) / 2.0, statistic / 2.0)


def _progressive_chi_square(pixels):
    """p-value terbesar dari beberapa bagian awal gambar.

    Banyak alat stego mengisi pesan dari piksel pertama. Pesan pendek terlihat
    di bagian awal, tetapi tertutup jika seluruh gambar diuji sekaligus.
    """
    samples = pixels.reshape(-1)  # urutan baris demi baris, R G B bergantian
    p_values = [
        _chi_square_p_value(samples[:samples.size * percent // 100])
        for percent in CHI_SQUARE_PREFIXES
    ]
    return max((value for value in p_values if value is not None), default=None)


def _variation(groups):
    """Kekasaran tiap kelompok 4 piksel: jumlah selisih piksel bertetangga."""
    return np.abs(np.diff(groups, axis=1)).sum(axis=1)


def _flip_positive(values):
    """F1: menukar 0-1, 2-3, 4-5, ... (sama dengan membalik LSB)."""
    return values ^ 1


def _flip_negative(values):
    """F-1: menukar -1-0, 1-2, 3-4, ..."""
    return ((values + 1) ^ 1) - 1


def _regular_minus_singular(groups, flip):
    """(R - S) / jumlah kelompok. Regular = lebih kasar setelah flip, Singular = lebih halus."""
    before = _variation(groups)
    after = _variation(np.where(_MASK, flip(groups), groups))
    return float(np.count_nonzero(after > before) - np.count_nonzero(after < before)) / len(groups)


def _rs_rate(channel):
    """RS analysis Fridrich-Goljan-Du: perkiraan bagian LSB yang terisi pesan (0 sampai 1).

    Pada foto bersih, F1 dan F-1 memberi selisih R - S yang hampir sama. Pesan di
    LSB memperkecil selisih F1 dan memperbesar selisih F-1. Dua titik pengukuran,
    gambar asli dan gambar dengan semua LSB dibalik, memberi persamaan kuadrat
    yang akarnya menunjukkan panjang pesan.

    Nilainya perkiraan. Saat LSB hampir penuh, hasilnya sering lebih rendah dari aslinya.
    """
    usable_length = len(channel) // 4 * 4
    if usable_length == 0:
        return None
    groups = channel[:usable_length].astype(np.int16).reshape(-1, 4)
    flipped = groups ^ 1

    d0 = _regular_minus_singular(groups, _flip_positive)
    d0_negative = _regular_minus_singular(groups, _flip_negative)
    d1 = _regular_minus_singular(flipped, _flip_positive)
    d1_negative = _regular_minus_singular(flipped, _flip_negative)

    # 2(d1 + d0) z^2 + (d-0 - d-1 - d1 - 3 d0) z + d0 - d-0 = 0
    a = 2 * (d1 + d0)
    b = d0_negative - d1_negative - d1 - 3 * d0
    c = d0 - d0_negative
    if abs(a) < 1e-12:
        if abs(b) < 1e-12:
            return None  # gambar terlalu polos untuk diukur
        root = -c / b
    else:
        spread = math.sqrt(max(b * b - 4 * a * c, 0.0))
        root = min((-b + spread) / (2 * a), (-b - spread) / (2 * a), key=abs)
    if abs(root - 0.5) < 1e-12:
        return 1.0
    return min(1.0, max(0.0, root / (root - 0.5)))


def _unsupported(reason):
    return {
        "stego_test_supported": False,
        "stego_test_error": reason,
        "chi_square_p_value": None,
        "chi_square_flag": None,
        "rs_rate": None,
        "rs_flag": None,
        "stego_suspected": None,
    }


def analyze_stego(record):
    """Run chi-square and RS indicators on one image.

    These tests are intended for lossless pixel-domain images. Their flags are
    triage indicators, not proof that data is hidden.
    """
    image_format = record.get("detected_format")
    if image_format not in SUPPORTED_FORMATS:
        return _unsupported(f"format {image_format or 'tidak diketahui'} tidak didukung")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(record["image_bytes"])) as image:
                if image.mode not in ("L", "LA", "RGB", "RGBA"):
                    # LSB pada gambar berpalet atau 16-bit bukan LSB warna 8-bit.
                    return _unsupported(f"mode warna {image.mode} tidak didukung")
                pixels = np.asarray(image.convert(image.mode[0] if image.mode[0] == "L" else "RGB"))
    except (
        OSError,
        ValueError,
        SyntaxError,
        EOFError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as err:
        return _unsupported(f"gambar tidak bisa dianalisis: {err}")

    pixels = pixels.reshape(-1, 1 if pixels.ndim == 2 else 3)
    rates = [_rs_rate(pixels[:, index]) for index in range(pixels.shape[1])]
    rates = [rate for rate in rates if rate is not None]
    rs_rate = sum(rates) / len(rates) if rates else None
    chi_square_p_value = _progressive_chi_square(pixels)
    if chi_square_p_value is None and rs_rate is None:
        return _unsupported("variasi piksel tidak cukup untuk uji Chi-square/RS")

    chi_square_flag = (
        chi_square_p_value >= CHI_SQUARE_THRESHOLD
        if chi_square_p_value is not None else None
    )
    rs_flag = rs_rate >= RS_RATE_THRESHOLD if rs_rate is not None else None
    available_flags = [
        flag for flag in (chi_square_flag, rs_flag) if flag is not None
    ]
    return {
        "stego_test_supported": True,
        "stego_test_error": None,
        "chi_square_p_value": chi_square_p_value,
        "chi_square_flag": chi_square_flag,
        "rs_rate": rs_rate,
        "rs_flag": rs_flag,
        "stego_suspected": any(available_flags) if available_flags else None,
    }
