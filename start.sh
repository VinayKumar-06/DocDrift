#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -f .env ]; then
  set -a
  . ./.env
  set +a
fi
export PYTHONPATH="$PWD/src"
export DOCDRIFT_ORIGIN="${DOCDRIFT_ORIGIN:-http://127.0.0.1:8766}"
export DOCDRIFT_DATA="${DOCDRIFT_DATA:-.data/local}"
if [ ! -x .venv/bin/python ]; then
  for py in python3.12 python3.13 python3.14 python3; do
    if "$py" -c 'import sys;sys.exit(sys.version_info < (3,12))' 2>/dev/null; then
      "$py" -m venv .venv
      break
    fi
  done
fi
if [ ! -x .venv/bin/python ]; then
  echo 'Please install Python 3.12 or newer.' >&2
  exit 1
fi
if ! .venv/bin/python -c 'import uvicorn,fastapi,cryptography,certifi' 2>/dev/null; then
  .venv/bin/python -m pip install '.[web]'
fi
.venv/bin/python scripts/bundle.py
if [ ! -f web/dist/index.html ]; then
  (cd web && npm ci --no-audit --no-fund && npm run build)
fi
echo "DocDrift at $DOCDRIFT_ORIGIN"
exec .venv/bin/python -m uvicorn docdrift.api.main:create_app --factory --host 127.0.0.1 --port "${PORT:-8766}" --no-access-log
