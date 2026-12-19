#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ ! -x .venv/bin/python ]]; then
    echo "Crie o ambiente .venv e instale requirements.txt conforme o README."
    exit 1
fi

# O terminal pode carregar PYTHONPATH do ROS 2 (Python 3.10).
# A aplicação usa exclusivamente as bibliotecas do seu ambiente virtual.
exec env -u PYTHONPATH -u PYTHONHOME .venv/bin/python -m streamlit run app_web.py "$@"
