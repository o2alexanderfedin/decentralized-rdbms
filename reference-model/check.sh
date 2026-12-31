#!/bin/sh
# Rebuild deterministic evidence without overwriting the reviewed artifacts.
set -eu
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
python3 verify.py --output "$tmp"
diff -r evidence "$tmp"
python3 -m unittest -v
