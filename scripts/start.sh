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

# Load .env if present; AGENT_MODE given on the command line wins
REQUESTED_AGENT_MODE="$AGENT_MODE"
if [ -f "backend/.env" ]; then
    export $(grep -v '^#' backend/.env | xargs)
elif [ -f ".env" ]; then
    export $(grep -v '^#' .env | xargs)
fi

if [ -n "$REQUESTED_AGENT_MODE" ]; then
    export AGENT_MODE="$REQUESTED_AGENT_MODE"
fi

HOST="${DUCK_BRIDGE_HOST:-127.0.0.1}"
PORT="${DUCK_BRIDGE_PORT:-8787}"

# If port is already in use, stop previous instance gracefully
if lsof -Pi :$PORT -sTCP:LISTEN -t >/dev/null 2>&1; then
    echo "Port $PORT is currently in use. Stopping previous instance..."
    EXISTING_PIDS=$(lsof -Pi :$PORT -sTCP:LISTEN -t)
    for p in $EXISTING_PIDS; do
        kill -TERM "$p" 2>/dev/null || kill -9 "$p" 2>/dev/null || true
    done
    sleep 1
fi

echo "Starting server on http://${HOST}:${PORT}"
exec uvicorn backend.app.main:app --host "$HOST" --port "$PORT" --log-level info
