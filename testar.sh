#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ ! -x .venv/bin/python ]]; then
    echo "Crie o ambiente .venv e instale requirements-dev.txt conforme o README."
    exit 1
fi

env -u PYTHONPATH -u PYTHONHOME .venv/bin/python -m pytest -q
env -u PYTHONPATH -u PYTHONHOME .venv/bin/python -m ruff check .
env -u PYTHONPATH -u PYTHONHOME .venv/bin/python -m ruff format --check .
