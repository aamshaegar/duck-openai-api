#!/usr/bin/env python3
"""Print today's requests and estimated tokens from the running bridge. Used by "make usage"."""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_settings() -> dict:
    """Read the same file as start.sh: backend/.env if it exists, otherwise .env."""
    path = next((p for p in (ROOT / "backend/.env", ROOT / ".env") if p.is_file()), None)
    lines = path.read_text().splitlines() if path else []
    pairs = (line.split("=", 1) for line in lines if "=" in line and not line.lstrip().startswith("#"))
    return {**os.environ, **{key.strip(): value.strip().strip("\"'") for key, value in pairs}}


def format_usage(usage: dict) -> str:
    row = "{:<9} {:<28} {:>8} {:>8} {:>8}  {}".format
    lines = [row("Time UTC", "Model", "Sent", "Received", "Total", "Expected cost")]
    for r in usage["recent"]:
        lines.append(row(r["time_utc"][11:19], r["model"], r["prompt_tokens"], r["completion_tokens"],
                         r["total_tokens"], r["expected_cost"]))
    lines += ["", "By model"]
    for name, m in usage["models"].items():
        lines.append(row(f"{m['requests']} req", name, m["prompt_tokens"], m["completion_tokens"],
                         m["total_tokens"], m["expected_cost"]))
    lines += ["", f"{usage['day_utc']}: {usage['requests']} requests, about {usage['total_tokens']} tokens",
              usage["note"]]
    return "\n".join(lines)


def main() -> None:
    settings = load_settings()
    url = f"http://{settings.get('DUCK_BRIDGE_HOST') or '127.0.0.1'}:{settings.get('DUCK_BRIDGE_PORT') or 8787}/v1/usage"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {settings.get('DUCK_BRIDGE_API_KEY', '')}"})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            print(format_usage(json.load(response)))
    except urllib.error.HTTPError as error:
        sys.exit(f"The bridge refused the request (HTTP {error.code}). "
                 "Check DUCK_BRIDGE_API_KEY in .env, and restart the bridge if it is an older version.")
    except OSError:
        sys.exit("The bridge is not running. Start it with: make agent")


if __name__ == "__main__":
    main()
