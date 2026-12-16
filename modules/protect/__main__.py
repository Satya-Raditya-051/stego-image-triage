"""Menjalankan Modul 2 sendiri.

    python -m modules.protect run evidence.raw --examiner "Nama"
    python -m modules.protect verify
"""

import argparse
import getpass
import sys

from .custody_log import CustodyLogError, verify_log
from .session import EvidenceChangedError, ProtectSession

DEFAULT_LOG = "output/custody.jsonl"


def run(args):
    from modules.collect.collect import stream_images_from_disk

    try:
        with ProtectSession(args.evidence, args.log, args.examiner) as session:
            for record in session.protect(stream_images_from_disk(args.evidence)):
                print(f"{record['sha256']}  {record['file_path']}")
    except (CustodyLogError, EvidenceChangedError, OSError, ValueError) as err:
        print(f"[PROTECT][ERROR] {err}", file=sys.stderr)
        return 1

    print(f"\n[*] Gambar di-hash : {session.images_hashed}")
    print("[*] Bukti          : TIDAK BERUBAH (SHA-256 awal = akhir)")
    print(f"[*] Custody log    : {session.log_path}")
    print(f"[*] Head hash      : {session.head_hash}")
    return 0


def verify(args):
    try:
        check = verify_log(args.log)
    except OSError as err:
        print(f"[PROTECT][ERROR] {err}", file=sys.stderr)
        return 1
    if not check.ok:
        print(f"[!] Custody log BERMASALAH di {check.error}")
        return 1
    print(f"[*] Custody log utuh: {check.entries} entri")
    print(f"[*] Head hash: {check.head_hash}")
    return 0


def main():
    parser = argparse.ArgumentParser(prog="python -m modules.protect")
    commands = parser.add_subparsers(dest="command", required=True)

    run_parser = commands.add_parser("run", help="hash bukti dan semua gambarnya")
    run_parser.add_argument("evidence", help="disk image (.raw atau .E01)")
    run_parser.add_argument("--log", default=DEFAULT_LOG)
    run_parser.add_argument("--examiner", default=getpass.getuser())
    run_parser.set_defaults(action=run)

    verify_parser = commands.add_parser("verify", help="periksa keutuhan custody log")
    verify_parser.add_argument("--log", default=DEFAULT_LOG)
    verify_parser.set_defaults(action=verify)

    args = parser.parse_args()
    return args.action(args)


if __name__ == "__main__":
    sys.exit(main())
