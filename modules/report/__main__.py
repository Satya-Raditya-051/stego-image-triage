"""Baca pesan dari satu file gambar: python -m modules.report gambar.png"""

import sys

from modules.collect.collect import detect_image_format

from .message import read_message

if len(sys.argv) != 2:
    sys.exit("Penggunaan: python -m modules.report gambar.png")
with open(sys.argv[1], "rb") as image:
    data = image.read()
# stego_suspected=True supaya zsteg juga dicoba jika terpasang.
result = read_message({"image_bytes": data, "stego_suspected": True,
                       "detected_format": detect_image_format(data[:138], len(data))})
if result["message_text"] is None:
    sys.exit("Tidak ada pesan yang terbaca. Ini tidak berarti gambarnya bersih.")
print(f"{result['message_tool']} ({result['message_method']}):")
print("".join(c if c.isprintable() or c == "\n" else "?" for c in result["message_text"]))
