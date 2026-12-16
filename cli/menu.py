"""Menu interaktif, muncul saat main.py dijalankan tanpa perintah."""

import getpass
import shlex

from rich.prompt import Prompt
from rich.text import Text

from . import screens
from .explain import explain
from .theme import ACCENT, LIGHT, banner, console, safe

# (judul, command, penjelasan)
ITEMS = [
    ("Jalankan pemeriksaan", "python main.py run <bukti>",
     "Proses disk image dengan semua modul yang tersedia"),
    ("Periksa custody log", "python main.py verify",
     "Pastikan catatan tidak pernah diubah"),
    ("Simulasi gangguan", "python main.py simulate",
     "Log dipalsukan dan bukti diubah, memakai salinan"),
    ("Peragaan edge features", "python main.py explain",
     "Lima langkah Modul 3 seperti di slide dosen"),
    ("Cek kesiapan", "python main.py check",
     "Periksa library dan file sebelum demo"),
    ("Keluar", "Ctrl+C", ""),
]


def ask(question, default):
    return Prompt.ask(Text(question, style=ACCENT), default=default, console=console)


def show_command(*args):
    """Tampilkan command lengkap yang setara dengan pilihan di menu."""
    command = shlex.join(["python", "main.py", *args])
    console.print()
    console.print(Text.assemble(("$ ", "dim"), (safe(command), f"bold {LIGHT}")))
    console.print()


def menu(evidence, log_path):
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
        choice = Prompt.ask(Text("Pilih", style=ACCENT), console=console,
                            choices=[str(n) for n in range(1, len(ITEMS) + 1)], default="1")
        if choice == "1":
            evidence = ask("Disk image", evidence)
            examiner = ask("Nama pemeriksa", examiner)
            show_command("run", evidence, "--log", log_path, "--examiner", examiner)
            screens.run(evidence, log_path, examiner)
        elif choice == "2":
            log_to_check = ask("Custody log", log_path)
            show_command("verify", "--log", log_to_check)
            screens.verify(log_to_check)
        elif choice == "3":
            practice = ask("Disk image latihan", evidence)
            show_command("simulate", practice)
            screens.simulate(practice)
        elif choice == "4":
            practice = ask("Disk image", evidence)
            show_command("explain", practice)
            explain(practice)
        elif choice == "5":
            show_command("check", evidence)
            screens.check(evidence)
        else:
            return 0
        console.print()
        console.input(Text.assemble(("Tekan ", ACCENT), ("Enter", f"bold {ACCENT}"),
                                    (" untuk kembali ke menu…", ACCENT)))
