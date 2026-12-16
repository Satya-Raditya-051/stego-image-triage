"""Menu interaktif, muncul saat main.py dijalankan tanpa perintah."""

import getpass
import os
import shlex

from rich.prompt import Prompt
from rich.text import Text

from . import screens
from .explain import explain
from .theme import ACCENT, BAD, LIGHT, banner, console, safe

# (judul, command, penjelasan)
ITEMS = [
    ("Periksa disk image", "python main.py run <bukti>",
     "Cari gambar, hitung hash, ukur tepi, lalu deteksi pesan tersembunyi"),
    ("Periksa custody log", "python main.py verify",
     "Pastikan catatan bukti tidak pernah diubah"),
    ("Simulasi gangguan", "python main.py simulate",
     "Log dipalsukan dan bukti diubah, memakai salinan"),
    ("Peragaan statistik tepi", "python main.py explain",
     "Dari grayscale dan Sobel sampai empat angka statistik"),
    ("Buka laporan", "python main.py report",
     "Tampilkan report.html terakhir di browser"),
    ("Keluar", "Ctrl+C", ""),
]


def ask(question, default):
    """Pertanyaan dengan jawaban bawaan. Tekan Enter untuk memakainya."""
    return Prompt.ask(Text(question, style=ACCENT), default=default, console=console)


def ask_file(question, default):
    """Tanya path sampai filenya ada, supaya salah ketik tidak menghentikan demo."""
    while True:
        # Path hasil drag-and-drop ke terminal sering diapit tanda kutip.
        path = os.path.expanduser(ask(question, default).strip().strip("'\""))
        if os.path.isfile(path):
            return path
        console.print(Text(f"  File tidak ditemukan: {safe(path)}", style=BAD))


def show_command(*args):
    """Tampilkan command lengkap yang setara dengan pilihan di menu."""
    command = shlex.join(["python", "main.py", *args])
    console.print()
    console.print(Text.assemble(("$ ", "dim"), (safe(command), f"bold {LIGHT}")))
    console.print()


def menu(evidence, log_path):
    """Tampilkan menu berulang kali sampai pengguna memilih keluar."""
    examiner = getpass.getuser()
    while True:
        console.clear()
        banner()
        for number, (title, command, description) in enumerate(ITEMS, start=1):
            console.print(Text.assemble((f" {number}. ", "dim"), (title, "bold"),
                                        (f"  ({command})", ACCENT)))
            if description:
                console.print(Text("    " + description, style="dim"))
        console.print()
        # Prompt hanya menerima angka yang ada di menu.
        choice = Prompt.ask(Text("Pilih", style=ACCENT), console=console,
                            choices=[str(n) for n in range(1, len(ITEMS) + 1)], default="1")
        if choice == "1":
            evidence = ask_file("Disk image", evidence)
            examiner = ask("Nama pemeriksa", examiner)
            # Command yang sama bisa dijalankan langsung tanpa menu.
            show_command("run", evidence, "--log", log_path, "--examiner", examiner)
            screens.run(evidence, log_path, examiner)
        elif choice == "2":
            log_to_check = ask_file("Custody log", log_path)
            show_command("verify", "--log", log_to_check)
            screens.verify(log_to_check)
        elif choice == "3":
            chosen = ask_file("Disk image", evidence)
            show_command("simulate", chosen)
            screens.simulate(chosen)
        elif choice == "4":
            chosen = ask_file("Disk image", evidence)
            show_command("explain", chosen)
            explain(chosen)
        elif choice == "5":
            show_command("report")
            screens.open_report("output/report.html")
        else:
            return 0
        console.print()
        # Beri waktu membaca hasil sebelum layar dibersihkan.
        console.input(Text.assemble(("Tekan ", ACCENT), ("Enter", f"bold {ACCENT}"),
                                    (" untuk kembali ke menu…", ACCENT)))
