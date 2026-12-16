"""Spatial-domain steganalysis indicators for lossless raster images."""

import io
import math
import warnings

import numpy as np
from PIL import Image

SUPPORTED_FORMATS = {"PNG", "BMP", "NETPBM"}
CHI_SQUARE_THRESHOLD = 0.95
RS_BALANCE_THRESHOLD = 0.10
_MASK = (0, 1, 1, 0)
_INVERSE_MASK = (1, 0, 0, 1)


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


def _chi_square_p_value(channel):
    histogram = np.bincount(channel, minlength=256).astype(np.float64)
    even = histogram[0::2]
    odd = histogram[1::2]
    totals = even + odd
    active = totals > 0
    degrees_of_freedom = int(active.sum()) - 1
    if degrees_of_freedom <= 0:
        return None
    statistic = float((((even[active] - odd[active]) ** 2) / totals[active]).sum())
    return _regularized_gamma_q(degrees_of_freedom / 2.0, statistic / 2.0)


def _variation(groups):
    return np.abs(groups[:, 1:] - groups[:, :-1]).sum(axis=1)


def _flip(groups, mask):
    flipped = groups.copy()
    for index, bit in enumerate(mask):
        if bit:
            flipped[:, index] ^= 1
    return flipped


def _regular_singular_counts(channels):
    counts = {"regular": 0, "singular": 0, "inverse_regular": 0, "inverse_singular": 0}
    for channel in channels:
        usable_length = (len(channel) // 4) * 4
        if usable_length == 0:
            continue
        groups = channel[:usable_length].astype(np.int16).reshape(-1, 4)
        original_variation = _variation(groups)
        for mask, regular_key, singular_key in (
            (_MASK, "regular", "singular"),
            (_INVERSE_MASK, "inverse_regular", "inverse_singular"),
        ):
            changed_variation = _variation(_flip(groups, mask))
            counts[regular_key] += int(np.count_nonzero(changed_variation > original_variation))
            counts[singular_key] += int(np.count_nonzero(changed_variation < original_variation))

    regular_total = counts["regular"] + counts["singular"]
    inverse_total = counts["inverse_regular"] + counts["inverse_singular"]
    if not regular_total or not inverse_total:
        return None

    regular_delta = (counts["regular"] - counts["singular"]) / regular_total
    inverse_delta = (
        counts["inverse_regular"] - counts["inverse_singular"]
    ) / inverse_total
    # LSB replacement tends to reduce both regular/singular differences.
    # Treat this only as a weak indicator, not an embedding-rate estimate.
    indicator = (
        regular_delta * inverse_delta >= 0
        and abs(regular_delta) + abs(inverse_delta) <= RS_BALANCE_THRESHOLD
    )
    return {
        **counts,
        "regular_delta": regular_delta,
        "inverse_delta": inverse_delta,
        "indicator": indicator,
    }


def _unsupported(reason):
    return {
        "stego_test_supported": False,
        "stego_test_error": reason,
        "chi_square_p_value": None,
        "chi_square_flag": None,
        "rs_result": None,
        "rs_flag": None,
        "stego_suspected": None,
    }


def analyze_stego(record):
    """Run chi-square and RS indicators on a detected spatial outlier.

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
                pixels = np.asarray(image.convert("RGB"), dtype=np.uint8)
    except (
        OSError,
        ValueError,
        SyntaxError,
        EOFError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as err:
        return _unsupported(f"gambar tidak bisa dianalisis: {err}")

    channels = [pixels[..., index].reshape(-1) for index in range(3)]
    p_values = [
        value for value in (_chi_square_p_value(channel) for channel in channels)
        if value is not None
    ]
    rs_result = _regular_singular_counts(channels)
    if not p_values and rs_result is None:
        return _unsupported("jumlah piksel tidak cukup untuk uji Chi-square/RS")

    chi_square_p_value = max(p_values) if p_values else None
    chi_square_flag = (
        chi_square_p_value >= CHI_SQUARE_THRESHOLD
        if chi_square_p_value is not None else None
    )
    rs_flag = rs_result["indicator"] if rs_result is not None else None
    available_flags = [
        flag for flag in (chi_square_flag, rs_flag) if flag is not None
    ]
    return {
        "stego_test_supported": True,
        "stego_test_error": None,
        "chi_square_p_value": chi_square_p_value,
        "chi_square_flag": chi_square_flag,
        "rs_result": rs_result,
        "rs_flag": rs_flag,
        "stego_suspected": any(available_flags) if available_flags else None,
    }
