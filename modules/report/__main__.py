"""Baca pesan dari satu file gambar: python -m modules.report gambar.png"""

import sys

from modules.collect.collect import detect_image_format

from .message import read_message

if len(sys.argv) != 2:
    # Perintah mandiri menerima tepat satu gambar, bukan disk image.
    sys.exit("Penggunaan: python -m modules.report gambar.png")
# Baca gambar sebagai byte supaya pembaca LSB memakai data yang sama dengan pipeline.
with open(sys.argv[1], "rb") as image:
    data = image.read()
# stego_suspected=True supaya zsteg juga dicoba jika terpasang.
# Format dikenali dari signature file, bukan dari nama berkas.
result = read_message({"image_bytes": data, "stego_suspected": True,
                       "detected_format": detect_image_format(data[:138], len(data))})
# Ketiadaan pesan terbaca tidak sama dengan bukti bahwa gambar bersih.
if result["message_text"] is None:
    sys.exit("Tidak ada pesan yang terbaca. Ini tidak berarti gambarnya bersih.")
# Cetak metode yang berhasil agar hasil bisa diperiksa ulang.
print(f"{result['message_tool']} ({result['message_method']}):")
# Ganti karakter kontrol agar pesan tidak mengubah perilaku terminal.
print("".join(c if c.isprintable() or c == "\n" else "?" for c in result["message_text"]))
