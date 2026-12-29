#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

echo "=== Running Duck.ai API Bridge Test Suite ==="

if [ ! -d ".venv" ]; then
    echo "Virtual environment not found. Please run scripts/start.sh or set up .venv first."
    exit 1
fi

source .venv/bin/activate
exec pytest backend/tests/ extension/tests/ -v
