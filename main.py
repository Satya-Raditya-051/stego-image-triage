"""Stego Image Triage.

    python main.py                                   menu interaktif
    python main.py run evidence.raw --examiner Nama  proses modul 1-4
    python main.py verify                            periksa custody log
    python main.py simulate                          simulasi gangguan
    python main.py explain                           peragaan Modul 3
    python main.py check                             cek kesiapan demo
"""

import argparse
import getpass
import sys

DEFAULT_EVIDENCE = "test_data/evidence.raw"
DEFAULT_LOG = "output/custody.jsonl"
DEFAULT_SUSPECTS = "output/suspects.csv"


def parse_args():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command")

    run = commands.add_parser("run", help="proses disk image")
    run.add_argument("evidence", help="disk image (.raw atau .E01)")
    run.add_argument("--log", default=DEFAULT_LOG)
    run.add_argument("--examiner", default=getpass.getuser())
    run.add_argument("--suspects", default=DEFAULT_SUSPECTS)
    run.add_argument("--outliers-only", action="store_true",
                     help="uji stego hanya pada outlier DenStream")

    verify = commands.add_parser("verify", help="periksa custody log")
    verify.add_argument("--log", default=DEFAULT_LOG)

    explain = commands.add_parser("explain", help="peragaan Modul 3 (edge features)")
    explain.add_argument("evidence", nargs="?", default=DEFAULT_EVIDENCE)
    explain.add_argument("--image", help="path gambar di dalam disk image")

    for name, text in (("simulate", "simulasi gangguan"), ("check", "cek kesiapan demo")):
        command = commands.add_parser(name, help=text)
        command.add_argument("evidence", nargs="?", default=DEFAULT_EVIDENCE)
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        from cli import screens
        from cli.explain import explain
        from cli.menu import menu
        from cli.theme import banner
    except ModuleNotFoundError as err:
        print(f"Library '{err.name}' belum terpasang. Jalankan: pip install -r requirements.txt")
        return 1

    try:
        if args.command is None:
            return menu(DEFAULT_EVIDENCE, DEFAULT_LOG)
        banner()
        if args.command == "run":
            return screens.run(args.evidence, args.log, args.examiner, args.suspects,
                               args.outliers_only)
        if args.command == "verify":
            return screens.verify(args.log)
        if args.command == "explain":
            return explain(args.evidence, args.image)
        if args.command == "simulate":
            return screens.simulate(args.evidence)
        return screens.check(args.evidence)
    except (KeyboardInterrupt, EOFError):
        print("\nDihentikan.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
