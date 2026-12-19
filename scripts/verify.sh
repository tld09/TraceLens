#!/bin/sh
# Run from the extracted portable test kit. No installation outside the temporary directory.
set -eu
cd "$(dirname "$0")"
umask 077
export PYTHONNOUSERSITE=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_INDEX=1
unset PYTHONPATH PYTHONHOME
case "$#" in 0) ;; 1) test "$1" = --demo || exit 2 ;; *) exit 2 ;; esac
python=""
for candidate in python3.12 python3.13 python3.14 python3.15 python3; do
    if command -v "$candidate" >/dev/null && "$candidate" -I -c 'import sys; sys.exit(not (sys.implementation.name=="cpython" and (3,12)<=sys.version_info<(3,16)))'; then
        python="$candidate"
        break
    fi
done
if [ -z "$python" ]; then
    echo "Install CPython 3.12–3.15 with venv and pip, then run this check again." >&2
    exit 2
fi
temp="$(mktemp -d "${TMPDIR:-/tmp}/tracelens.XXXXXXXX")"
trap 'rm -rf -- "$temp"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
"$python" -I -m venv "$temp/env"
"$temp/env/bin/python" -I -m pip --isolated install --disable-pip-version-check --quiet --no-index --no-cache-dir --only-binary=:all: --find-links wheels --require-hashes -r requirements.txt
"$temp/env/bin/python" -I -m pip --isolated check
"$temp/env/bin/python" -I smoke.py
if [ "$#" -gt 0 ]; then
    echo "Open the printed local URL. Only run code you trust. Press Ctrl+C to stop and discard the demo history."
    "$temp/env/bin/tracelens" --db "$temp/demo.sqlite" serve --demo --port 0
fi
