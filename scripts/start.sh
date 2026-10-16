#!/usr/bin/env bash
set -e

# Change to project root directory
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

echo "=== Starting Duck.ai GPT-6 Luna API Bridge ==="

# Check virtual environment
if [ ! -d ".venv" ]; then
    echo "Virtual environment not found. Setting up..."
    if command -v uv &> /dev/null; then
        uv venv .venv
        source .venv/bin/activate
        uv pip install -r backend/requirements.txt
    else
        python3 -m venv .venv
        source .venv/bin/activate
        pip install -r backend/requirements.txt
    fi
else
    source .venv/bin/activate
fi

# Load .env if present
if [ -f "backend/.env" ]; then
    export $(grep -v '^#' backend/.env | xargs)
elif [ -f ".env" ]; then
    export $(grep -v '^#' .env | xargs)
fi

HOST="${DUCK_BRIDGE_HOST:-127.0.0.1}"
PORT="${DUCK_BRIDGE_PORT:-8787}"

echo "Starting server on http://${HOST}:${PORT}"
exec uvicorn backend.app.main:app --host "$HOST" --port "$PORT" --log-level info
