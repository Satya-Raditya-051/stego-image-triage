"""Menjalankan Modul 3 pada file gambar biasa, untuk latihan dan pengecekan.

    python -m modules.extract foto1.png foto2.png
"""

import sys

from .features import FEATURE_NAMES, extract


def main():
    """Cetak keempat statistik untuk setiap file yang diberikan."""
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    failed = False
    # Baris judul kolom: mean, variance, skewness, kurtosis.
    print("".join(f"{name:>12}" for name in FEATURE_NAMES) + "  file")
    for path in sys.argv[1:]:
        try:
            with open(path, "rb") as file:
                # extract() yang sama dengan pipeline, jadi angkanya pasti konsisten.
                record = extract({"image_bytes": file.read()})
        except OSError as err:
            record = {"features": None, "extract_error": str(err)}
        # File yang gagal dilaporkan, lalu lanjut ke file berikutnya.
        if record["features"] is None:
            failed = True
            print(f"[EXTRACT][WARN] {path}: {record['extract_error']}")
        else:
            print("".join(f"{value:12.4f}" for value in record["features"]) + f"  {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
