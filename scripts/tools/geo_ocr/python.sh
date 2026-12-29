#!/bin/sh
set -eu

if [ "$#" -eq 0 ]; then
    echo "Usage: GEO_OCR_PYTHON=/path/to/python scripts/tools/geo_ocr/python.sh SCRIPT [ARGS...]" >&2
    exit 2
fi

cd "$(dirname "$0")/../../.."
if [ -n "${GEO_OCR_PYTHON:-}" ]; then
    PYTHON="$GEO_OCR_PYTHON"
elif [ -x .venv-vectorize/bin/python ]; then
    PYTHON=.venv-vectorize/bin/python
else
    PYTHON=python3
fi
exec "$PYTHON" "$@"
