#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [ ! -f .env.termux ]; then
  echo "ابتدا اجرا کنید: bash scripts/termux-setup.sh"
  exit 1
fi
if [ ! -x .venv-termux/bin/python ]; then
  echo "محیط Python پیدا نشد؛ ابتدا setup را اجرا کنید."
  exit 1
fi

set -a
source .env.termux
set +a

cd backend
echo "MAHDYAR API is starting on http://127.0.0.1:8000"
exec ../.venv-termux/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000 --http h11
