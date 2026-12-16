"""Stego Image Triage.

    python main.py                                   menu interaktif
    python main.py run evidence.raw --examiner Nama  periksa disk image
    python main.py verify                            periksa custody log
    python main.py simulate                          simulasi gangguan
    python main.py explain                           peragaan statistik tepi
    python main.py report                            buka laporan terakhir di browser
    python main.py check                             cek library dan file bukti
"""

import argparse
import getpass
import sys

# Nilai yang dipakai jika tidak disebutkan di command.
DEFAULT_EVIDENCE = "test_data/latihan.raw"
DEFAULT_LOG = "output/custody.jsonl"
DEFAULT_SUSPECTS = "output/suspects.csv"
DEFAULT_REPORT = "output/report.html"


def parse_args():
    """Daftar semua perintah dan pilihannya. Lihat: python main.py --help"""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command")

    # run: pemeriksaan lengkap terhadap disk image.
    run = commands.add_parser("run", help="periksa disk image")
    run.add_argument("evidence", help="disk image (.raw atau .E01)")
    run.add_argument("--log", default=DEFAULT_LOG)
    run.add_argument("--examiner", default=getpass.getuser())
    run.add_argument("--suspects", default=DEFAULT_SUSPECTS)
    run.add_argument("--report", default=DEFAULT_REPORT)
    run.add_argument("--outliers-only", action="store_true",
                     help="uji stego hanya pada outlier DenStream")

    # verify: periksa rantai hash custody log.
    verify = commands.add_parser("verify", help="periksa custody log")
    verify.add_argument("--log", default=DEFAULT_LOG)

    # explain: peragaan langkah Modul 3 pada satu gambar.
    explain = commands.add_parser("explain", help="peragaan statistik tepi (Modul 3)")
    explain.add_argument("evidence", nargs="?", default=DEFAULT_EVIDENCE)
    explain.add_argument("--image", help="path gambar di dalam disk image")

    # report: buka laporan yang sudah ditulis oleh run.
    report = commands.add_parser("report", help="buka laporan terakhir di browser")
    report.add_argument("--report", default=DEFAULT_REPORT)

    # simulate dan check hanya membutuhkan path bukti, jadi dibuat bersamaan.
    for name, text in (("simulate", "simulasi gangguan"), ("check", "cek library dan file bukti")):
        command = commands.add_parser(name, help=text)
        command.add_argument("evidence", nargs="?", default=DEFAULT_EVIDENCE)
    return parser.parse_args()


def main():
    """Jalankan perintah yang dipilih dan kembalikan exit code-nya."""
    args = parse_args()
    try:
        # Di-import di sini supaya library yang belum terpasang menghasilkan petunjuk yang
        # jelas, bukan pesan error panjang.
        from cli import screens
        from cli.explain import explain
        from cli.menu import menu
        from cli.theme import banner
    except ModuleNotFoundError as err:
        print(f"Library '{err.name}' belum terpasang. Jalankan: pip install -r requirements.txt")
        return 1

    try:
        # Tanpa perintah, tampilkan menu interaktif.
        if args.command is None:
            return menu(DEFAULT_EVIDENCE, DEFAULT_LOG)
        banner()
        if args.command == "run":
            return screens.run(args.evidence, args.log, args.examiner, args.suspects,
                               args.outliers_only, args.report)
        if args.command == "report":
            return screens.open_report(args.report)
        if args.command == "verify":
            return screens.verify(args.log)
        if args.command == "explain":
            return explain(args.evidence, args.image)
        if args.command == "simulate":
            return screens.simulate(args.evidence)
        return screens.check(args.evidence)
    # Ctrl+C. Jika terjadi saat pemeriksaan, ProtectSession tetap mencatat verifikasi akhir.
    except (KeyboardInterrupt, EOFError):
        print("\nDihentikan.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
