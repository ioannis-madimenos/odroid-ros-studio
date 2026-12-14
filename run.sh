#!/usr/bin/env bash
# Starts ODROID ROS Studio. First run creates a private Python venv next to this script.
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "First run: creating virtual environment and installing dependencies..."
  python3 -m venv .venv
  .venv/bin/pip install --quiet --upgrade pip
  .venv/bin/pip install --quiet -r requirements.txt
fi
exec .venv/bin/python server.py "$@"
