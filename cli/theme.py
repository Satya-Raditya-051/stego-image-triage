"""Warna, logo, dan komponen tampilan yang dipakai bersama."""

import sys

from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.theme import Theme

ACCENT = "#1793D1"  # biru Arch Linux; ganti nilai ini untuk mengubah warna utama
# LIGHT untuk teks penting, SHADOW untuk bayangan logo.
LIGHT = "#8FD3F4"
SHADOW = "#0F5E86"
# Hijau = aman, merah = masalah, kuning = peringatan.
OK = "#7FB77E"
BAD = "#E05D5D"
WARN = "#E5C07B"

# Satu item per kata, supaya susunannya bisa mengikuti lebar terminal.
LOGO = [
    """\
███████╗████████╗███████╗ ██████╗  ██████╗
██╔════╝╚══██╔══╝██╔════╝██╔════╝ ██╔═══██╗
███████╗   ██║   █████╗  ██║  ███╗██║   ██║
╚════██║   ██║   ██╔══╝  ██║   ██║██║   ██║
███████║   ██║   ███████╗╚██████╔╝╚██████╔╝
╚══════╝   ╚═╝   ╚══════╝ ╚═════╝  ╚═════╝""",
    """\
██╗███╗   ███╗ █████╗  ██████╗ ███████╗
██║████╗ ████║██╔══██╗██╔════╝ ██╔════╝
██║██╔████╔██║███████║██║  ███╗█████╗
██║██║╚██╔╝██║██╔══██║██║   ██║██╔══╝
██║██║ ╚═╝ ██║██║  ██║╚██████╔╝███████╗
╚═╝╚═╝     ╚═╝╚═╝  ╚═╝ ╚═════╝ ╚══════╝""",
    """\
████████╗██████╗ ██╗ █████╗  ██████╗ ███████╗
╚══██╔══╝██╔══██╗██║██╔══██╗██╔════╝ ██╔════╝
   ██║   ██████╔╝██║███████║██║  ███╗█████╗
   ██║   ██╔══██╗██║██╔══██║██║   ██║██╔══╝
   ██║   ██║  ██║██║██║  ██║╚██████╔╝███████╗
   ╚═╝   ╚═╝  ╚═╝╚═╝╚═╝  ╚═╝ ╚═════╝ ╚══════╝""",
]

# file= dikunci ke terminal asli, karena stdout dialihkan selama proses berjalan.
console = Console(file=sys.stdout, highlight=False, theme=Theme({
    "prompt.choices": LIGHT,
    "prompt.default": "dim",
}))


def safe(value):
    """Teks dari bukti bisa berisi kode kontrol terminal, jadi dibersihkan dulu."""
    return "".join(char if char.isprintable() else "?" for char in str(value))


def short(digest):
    """Delapan karakter pertama hash. Versi lengkapnya ada di custody log."""
    return digest[:8] + "…"


def box(content, color=ACCENT, title=None):
    """Kotak berbingkai untuk pesan penting."""
    if isinstance(content, str):
        content = Text(content)
    return Panel(content, border_style=color, title=title, title_align="left",
                 expand=False, padding=(0, 1))


def beside(left, right):
    """Gabungkan dua tulisan besar dalam satu baris."""
    left, right = left.split("\n"), right.split("\n")
    width = max(len(line) for line in left) + 3
    return "\n".join(a.ljust(width) + b for a, b in zip(left, right))


def logo(width):
    """Pilih susunan logo yang muat di lebar terminal."""
    stego, image, triage = LOGO
    # Coba susunan dua baris dulu, lalu satu kata per baris jika tidak muat.
    for art in (f"{beside(stego, image)}\n{triage}", "\n".join(LOGO)):
        if max(len(line) for line in art.split("\n")) <= width:
            break
    else:
        return Text("STEGO IMAGE TRIAGE", style=f"bold {ACCENT}")

    text = Text(no_wrap=True)
    for char in art:  # huruf biru terang, garis bayangannya biru gelap
        text.append(char, style=ACCENT if char == "█" else SHADOW)
    return text


def banner():
    """Logo dan judul di bagian atas setiap layar."""
    console.print()
    console.print(logo(console.width))
    console.print(Text.assemble(
        ("Deteksi pesan tersembunyi pada kumpulan gambar", LIGHT),
        ("  ·  Digital Forensics", "dim")))
    console.print()


def bar_chart(title, counts):
    """Grafik batang horizontal dari dictionary {label: jumlah}."""
    chart = Text(title + "\n", style="bold")
    # Batang terpanjang untuk jumlah terbanyak, yang lain mengikuti perbandingannya.
    highest = max(counts.values())
    for label, count in sorted(counts.items(), key=lambda item: -item[1]):
        length = max(1, round(count / highest * 24))
        chart.append(f"  {label:<8}", style="default not bold")
        chart.append("█" * length, style=f"{ACCENT} not bold")
        chart.append(f" {count}\n", style="default not bold")
    return chart
