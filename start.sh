#!/usr/bin/env bash
# One-command start (macOS / Linux):  ./start.sh
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
python -m pip install -q -r requirements.txt
python seed.py
python app.py "$@"
