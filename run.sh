#!/usr/bin/env bash
# Start ODROID ROS Studio without installing it (first run sets up ./.venv).
#   ./run.sh            desktop window
#   ./run.sh --browser  open in your web browser instead
cd "$(dirname "$0")"
PY=python3
[ -x .venv/bin/python ] && .venv/bin/python -c "import sys" >/dev/null 2>&1 && PY=.venv/bin/python
exec "$PY" studio.py "$@"
