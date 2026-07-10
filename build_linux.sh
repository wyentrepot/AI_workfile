#!/usr/bin/env sh
set -eu
BASE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$BASE"
python3 -m pip install --upgrade pyinstaller
PYTHONPATH=src python3 -m PyInstaller --noconfirm --clean --onefile \
  --name mclt-log-analyzer \
  --add-data "src/mclt_analyzer/web:mclt_analyzer/web" \
  packaging/entrypoint.py
echo "Linux executable: $BASE/dist/mclt-log-analyzer"
