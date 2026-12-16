#!/usr/bin/env bash
# Persiapan sekali saja di WSL/Linux: bash setup.sh
set -e
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
echo
echo "Selesai. Jalankan:"
echo "  source .venv/bin/activate"
echo "  python main.py"
