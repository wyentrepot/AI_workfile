#!/usr/bin/env sh
set -eu
BASE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PYTHONPATH="$BASE/src${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m mclt_analyzer serve "$@"
