"""Mencoba membaca isi pesan di LSB gambar.

Dua cara:
    1. Pembaca LSB bawaan. Cepat, jadi dijalankan pada semua gambar yang diuji.
    2. zsteg, jika terpasang. Lebih banyak pola, tetapi lambat, jadi hanya untuk gambar
       yang mencurigakan dan belum terbaca.

Yang bisa dibaca hanya pesan yang disisipkan berurutan dari piksel pertama dan tidak
dienkripsi. Pesan yang tidak terbaca BUKAN tanda bahwa gambarnya bersih.
"""

import glob
import io
import os
import re
import shutil
import subprocess
import tempfile
import warnings

import numpy as np
from PIL import Image

FORMATS = {"PNG", "BMP", "NETPBM"}  # format tanpa kompresi lossy, LSB-nya tidak rusak
ZSTEG_SUFFIX = {"PNG": ".png", "BMP": ".bmp"}
ZSTEG_TIMEOUT = 20  # detik per gambar
MAX_BYTES = 4096  # bagian pesan yang dibaca, cukup untuk laporan
MAX_START = 16  # pesan boleh didahului header pendek, misalnya panjang pesan
MESSAGE_FIELDS = ("message_text", "message_method", "message_tool", "message_truncated")

# Kanal yang dicoba untuk tiap mode warna: (nama, urutan indeks kanal)
CHANNELS = {
    "L": [("grayscale", [0])],
    "RGB": [("RGB", [0, 1, 2]), ("BGR", [2, 1, 0]), ("R", [0]), ("G", [1]), ("B", [2])],
}
CHANNELS["RGBA"] = CHANNELS["RGB"] + [("RGBA", [0, 1, 2, 3]), ("A", [3])]

# Huruf yang bisa ditampilkan. � muncul jika byte-nya bukan UTF-8 yang sah.
PRINTABLE = r"[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f�]"
RUN = re.compile(PRINTABLE + "+")
# Penanda akhir yang umum dipakai program LSB sederhana.
DELIMITED = re.compile(rf"({PRINTABLE}{{2,}}?)(?:#####|=====|\*\*\*\*\*|\$t3g0|<END>|<EOF>)")
FILE_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": "PNG", b"PK\x03\x04": "ZIP", b"%PDF-": "PDF",
    b"\xff\xd8\xff\xe0": "JPEG", b"\xff\xd8\xff\xe1": "JPEG",
    b"Rar!\x1a\x07": "RAR", b"7z\xbc\xaf\x27\x1c": "7z",
}


def looks_like_text(text, minimum):
    """Bedakan tulisan dari bit acak yang kebetulan bisa dicetak."""
    # Pesan pendek atau karakter yang hampir semuanya sama mudah terjadi secara acak.
    if len(text) < minimum or len(set(text)) < min(5, minimum):
        return False
    # Aksara campuran pada teks pendek hampir selalu berasal dari bit acak.
    if len(text) < 40 and sum(not char.isascii() for char in text) > len(text) / 10:
        return False
    common = sum(char.isalnum() or char.isspace() for char in text) / len(text)
    # Teks pendek lebih mudah muncul karena kebetulan, jadi syaratnya lebih ketat.
    return common >= (0.75 if len(text) >= 12 else 0.9)


def looks_like_sentence(text):
    """Syarat lebih ketat untuk zsteg, yang menampilkan puluhan tebakan per gambar.

    Harus berisi beberapa kata yang wajar, atau berpola flag{...}.
    """
    if re.search(r"\b[A-Za-z]\w{1,15}\{[\w !?.,-]{4,}\}", text):
        return True
    tokens = [token.strip(".,:;!?()'\"-") for token in text.split()]
    # Kata wajar: huruf besar hanya di awal atau semuanya, dan ada huruf vokal.
    words = [token for token in tokens if re.fullmatch(r"[A-Z]?[a-z]{2,}|[A-Z]{3,}", token)
             and re.search(r"[aeiouAEIOU]", token)]
    return len(words) >= 2 and len(words) >= len(tokens) / 2


def _with_length_header(data):
    """Format "panjang + pesan": angka biner 2 atau 4 byte, dalam satuan byte atau bit."""
    for size in (4, 2):
        # Header yang berupa huruf sebenarnya awal pesan, misalnya "Ke" dari "Ketemu".
        if all(32 <= byte < 127 for byte in data[:size]):
            continue
        for order in ("big", "little"):
            value = int.from_bytes(data[:size], order)
            for length in (value, value // 8):
                body = data[size:size + length].decode("utf-8", "replace")
                if 4 <= length <= len(data) - size and RUN.fullmatch(body) \
                        and looks_like_text(body, 4):
                    return body
    return None


def find_message(data):
    """Cari tulisan atau file di awal deretan byte. None jika tidak ada."""
    # Signature file diperiksa sebelum decoding teks agar payload biner tidak hilang.
    for offset in range(9):
        for signature, name in FILE_SIGNATURES.items():
            if data.startswith(signature, offset):
                return f"[file {name} tersembunyi, bukan teks]"

    # Byte yang bukan UTF-8 diganti; pemeriksaan berikutnya menolak karakter pengganti.
    text = data.decode("utf-8", "replace")
    # Library Python "stegano" menulis "12:isi pesannya".
    header = re.match(r"(\d{1,7}):", text)
    if header:
        length = int(header[1])
        body = text[header.end():header.end() + length]
        complete = len(body) == length or len(text) >= MAX_BYTES // 2
        if length >= 4 and complete and RUN.fullmatch(body):
            return body
    delimited = DELIMITED.match(text)
    if delimited:
        return delimited[1]
    body = _with_length_header(data)
    if body:
        return body

    for run in RUN.finditer(text):
        if run.start() > MAX_START:
            break
        minimum = 12
        if run.start() == 0:
            # Akhir pesan yang jelas (0xFFFE atau byte nol) ikut menguatkan.
            rest = data[len(run[0].encode("utf-8")):]
            minimum = 4 if rest.startswith((b"\xff\xfe", b"\0\0\0")) else 8
        if looks_like_text(run[0], minimum):
            return run[0]
    return None


def _nine_value_message(pixels):
    """Pola tutorial populer: 3 piksel (9 nilai) per huruf, nilai ke-9 ganjil = selesai."""
    values = pixels[:MAX_BYTES * 3, :3].reshape(-1) & 1
    values = values[:len(values) // 9 * 9].reshape(-1, 9)
    stops = np.flatnonzero(values[:, 8])
    if not len(stops):
        return None
    text = np.packbits(values[:stops[0] + 1, :8]).tobytes().decode("utf-8", "replace")
    return text if RUN.fullmatch(text) and looks_like_text(text, 5) else None


def _load_pixels(image_bytes):
    """Piksel (tinggi, lebar, kanal) dan mode warnanya. None jika tidak bisa diuji."""
    with warnings.catch_warnings():
        # Gambar yang mengembang menjadi sangat besar ditolak, bukan dibuka.
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(image_bytes)) as image:
            mode = "L" if image.mode == "LA" else image.mode
            if mode not in CHANNELS:
                return None, None
            pixels = np.asarray(image.convert(mode))
    return pixels.reshape(*pixels.shape[:2], -1), mode


def read_lsb(image_bytes):
    """Coba beberapa pola LSB. Hasilnya (pesan, pola) atau None."""
    # Dekode hanya mode warna yang memiliki susunan kanal 8-bit yang dikenal.
    pixels, mode = _load_pixels(image_bytes)
    if pixels is None:
        return None
    needed = MAX_BYTES * 8  # satu kanal menyumbang satu bit per piksel
    height, width, depth = pixels.shape
    # Coba urutan piksel per baris dan per kolom karena alat penyisip bisa berbeda.
    orders = (
        ("per baris", pixels[:needed // width + 1].reshape(-1, depth)),
        ("per kolom", pixels[:, :needed // height + 1].transpose(1, 0, 2).reshape(-1, depth)),
    )
    for order_name, flat in orders:
        # RGB, BGR, dan kanal tunggal dicoba secara terpisah.
        for channel_name, channels in CHANNELS[mode]:
            bits = (flat[:, channels].reshape(-1) & 1)[:needed]
            # Kedua arah urutan bit dalam satu byte mungkin dipakai penyisip.
            for bit_order, note in (("big", ""), ("little", ", urutan bit dibalik")):
                found = find_message(np.packbits(bits, bitorder=bit_order).tobytes())
                if found:
                    return found, f"LSB {channel_name}, {order_name}{note}"
        if depth >= 3:
            found = _nine_value_message(flat)
            if found:
                return found, f"LSB RGB, {order_name}, 3 piksel per huruf"
    return None


def find_zsteg():
    """Lokasi zsteg, atau None. Folder gem milik user sering tidak ada di PATH."""
    in_home = glob.glob(os.path.expanduser("~/.local/share/gem/ruby/*/bin/zsteg"))
    return shutil.which("zsteg") or (in_home[0] if in_home else None)


def read_zsteg(image_bytes, image_format):
    """Jalankan zsteg pada salinan sementara. Hasilnya (pesan, pola) atau None."""
    # zsteg opsional dan hanya dipanggil untuk format yang didukung program itu.
    program = find_zsteg()
    if not program or image_format not in ZSTEG_SUFFIX:
        return None
    with tempfile.TemporaryDirectory() as folder:
        # File sementara memastikan byte bukti asli tidak diubah oleh alat luar.
        path = os.path.join(folder, "gambar" + ZSTEG_SUFFIX[image_format])
        with open(path, "wb") as file:
            file.write(image_bytes)
        try:
            result = subprocess.run([program, path], capture_output=True, text=True,
                                    errors="replace", timeout=ZSTEG_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired):
            return None
    # Contoh baris: b1,rgb,lsb,xy       .. text: "isi pesan"
    guesses = re.findall(r'(b\d\S*)\s+\.\. text: "(.*)"', result.stdout)
    readable = [(text, method) for method, text in guesses if looks_like_sentence(text)]
    # Tebakan terpanjang biasanya pola yang benar, yang pendek hanya potongannya.
    return max(readable, key=lambda item: len(item[0]), default=None)


def read_message(record):
    """Coba baca pesan pada satu gambar. Selalu mengembalikan semua MESSAGE_FIELDS."""
    # Nilai awal kosong menandakan belum ada metode yang berhasil membaca payload.
    found, tool = None, None
    image_format = record.get("detected_format")
    # Pembaca bawaan lebih murah, sehingga menjadi percobaan pertama.
    if image_format in FORMATS:
        try:
            found, tool = read_lsb(record["image_bytes"]), "pembaca LSB"
        except (OSError, ValueError, SyntaxError, EOFError,
                Image.DecompressionBombError, Image.DecompressionBombWarning):
            pass  # gambar rusak sudah dilaporkan oleh tahap Detect
        # zsteg lebih lambat; gunakan hanya jika pembaca awal gagal dan gambar mencurigakan.
        if not found and record.get("stego_suspected"):
            found, tool = read_zsteg(record["image_bytes"], image_format), "zsteg"
    # Bentuk hasil tetap konsisten agar pembuat CSV/HTML tidak memerlukan cabang khusus.
    if not found:
        return dict.fromkeys(MESSAGE_FIELDS)
    text, method = found
    # Satu kanal penuh menghasilkan MAX_BYTES byte, jadi lebih dari itu pasti terpotong.
    return {"message_text": text, "message_method": method, "message_tool": tool,
            "message_truncated": len(text.encode("utf-8")) >= MAX_BYTES - MAX_START}
