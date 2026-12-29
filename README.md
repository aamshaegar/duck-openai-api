# Duck.ai GPT-6 Luna → OpenAI-Compatible API Bridge for 9Router

A local, privacy-preserving bridge that exposes Duck.ai's free **GPT-6 Luna** model through a standard OpenAI-compatible API endpoint (`/v1/chat/completions`, `/v1/models`) and connects it seamlessly to **9Router**.

---

## Table of Contents

- [Overview](#overview)
- [Architecture & How It Works](#architecture--how-it-works)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
  - [1. Backend Setup](#1-backend-setup)
  - [2. Chrome Extension Build & Load](#2-chrome-extension-build--load)
- [Configuration](#configuration)
  - [Backend Configuration (`.env`)](#backend-configuration-env)
  - [Extension Configuration](#extension-configuration)
- [Running the Bridge](#running-the-bridge)
  - [Step 1: Start the Backend](#step-1-start-the-backend)
  - [Step 2: Prepare the Duck.ai Browser Tab](#step-2-prepare-the-duckai-browser-tab)
  - [Step 3: Connect Extension](#step-3-connect-extension)
- [API Reference & Usage Examples](#api-reference--usage-examples)
  - [1. Health Check (`GET /healthz`)](#1-health-check-get-healthz)
  - [2. List Models (`GET /v1/models`)](#2-list-models-get-v1models)
  - [3. Non-Streaming Chat Completion (`POST /v1/chat/completions`)](#3-non-streaming-chat-completion-post-v1chatcompletions)
  - [4. Streaming Chat Completion (`stream: true`)](#4-streaming-chat-completion-stream-true)
- [9Router Integration Guide](#9router-integration-guide)
- [Running Automated Tests](#running-automated-tests)
- [Known Limitations & Honest Compatibility](#known-limitations--honest-compatibility)
- [Troubleshooting & Diagnostics](#troubleshooting--diagnostics)
- [Security & Privacy](#security--privacy)

---

## Overview

DuckDuckGo AI Chat (`duck.ai`) offers privacy-preserving access to LLMs, including OpenAI's **GPT-6 Luna** on its free tier with zero account required. However, Duck.ai does not offer a public developer API.

This project creates a local bridge using:
1. **Python FastAPI Backend (`backend/`)**: Runs locally on `127.0.0.1:8787`, authenticates API requests, serializes conversation history, manages an asynchronous queue, and emits OpenAI-compliant SSE streams.
2. **Chrome Manifest V3 Extension (`extension/`)**: Injected into your active Duck.ai browser tab, controls visible UI controls, verifies the active model, types prompts, observes generated text incrementally via a `MutationObserver`, and detects rate limits and errors.

---

## Architecture & How It Works

```
[9Router / Client] 
       │ (HTTP: Bearer Auth)
       ▼
[FastAPI Backend :8787] 
       │ (Queue: 1 Active Job)
       │ (WebSocket: Token Auth)
       ▼
[Chrome MV3 Extension] 
       │ (DOM Automation)
       ▼
[Duck.ai Tab (GPT-6 Luna)]
```

- **Single Active Browser Job**: Enforced via `asyncio.Semaphore(1)` to eliminate race conditions in the browser tab.
- **Fresh Chat Isolation**: Every API request initiates a fresh Duck.ai chat to prevent prompt bleed across requests.
- **Transcript Serialization**: Multi-turn history (system instructions, user turns, assistant turns) is clearly compiled into a structured prompt for single-turn UI execution.
- **Real-Time Streaming**: Incremental DOM text updates are streamed as Server-Sent Events (SSE) `chat.completion.chunk` payloads ending in `data: [DONE]`.

---

## Prerequisites

- **macOS** (Apple Silicon or Intel), Linux, or Windows.
- **Python 3.11+** (Python 3.13 tested).
- **Google Chrome** (or Chromium-based browser like Brave, Edge).
- Optional: `uv` (recommended for fast Python virtual environments) or standard `pip`.
- **9Router** (v0.5.x+) running locally (e.g. at `http://127.0.0.1:20128`).

---

## Installation

### 1. Backend Setup

Clone or navigate to the repository:
```bash
cd /Users/erfan/Projects/duck-ai
```

Create a virtual environment and install dependencies:
```bash
# Using uv (fastest):
uv venv .venv
source .venv/bin/activate
uv pip install -r backend/requirements.txt

# Or using standard python:
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
```

### 2. Load Chrome Extension

1. Open Google Chrome and navigate to `chrome://extensions`.
2. Enable **Developer mode** (toggle in the top-right corner).
3. Click **Load unpacked** (top-left).
4. Select the `extension/` directory from this project (`/Users/erfan/Projects/duck-ai/extension`).
5. The **Duck.ai GPT-6 Luna Bridge** extension icon will appear in your Chrome toolbar.

---

## Configuration

### Backend Configuration (`.env`)

Copy the example configuration:
```bash
cp backend/.env.example .env
```

Settings in `.env`:
```ini
DUCK_BRIDGE_HOST=127.0.0.1
DUCK_BRIDGE_PORT=8787

# Set your desired API Key (used by 9Router / curl):
DUCK_BRIDGE_API_KEY=sk-duck-bridge-mysecretkey

# Set your desired Extension Auth Secret:
EXTENSION_AUTH_SECRET=my-extension-secret-token

QUEUE_MAX_SIZE=50
REQUEST_TIMEOUT_SECONDS=180
MIN_REQUEST_INTERVAL_SECONDS=2.0
STRICT_COMPATIBILITY_MODE=true
```

*(Note: If left blank or left at the placeholder values, the backend will automatically generate cryptographically random keys on startup and print them in the terminal.)*

### Extension Configuration

1. In Chrome, click the **Duck.ai Bridge** extension icon.
2. Click **Settings** (or right-click extension icon → **Options**).
3. Verify or enter:
   - **Backend WebSocket URL**: `ws://127.0.0.1:8787/ws/extension`
   - **Extension Authentication Secret**: Must match your `EXTENSION_AUTH_SECRET`.
4. Click **Save Settings**.

---

## Running the Bridge

### Step 1: Start the Backend

```bash
./scripts/start.sh
# Or using make:
make run
```

You will see the startup banner in your terminal:
```text
============================================================
Duck.ai GPT-6 Luna -> OpenAI API Bridge Started
Bind Address       : http://127.0.0.1:8787
OpenAI Base URL    : http://127.0.0.1:8787/v1
API Key            : sk-duck-...
Extension Secret   : ext-sec-...
Default Model      : gpt-6-luna
Strict Mode        : True
============================================================
```

### Step 2: Prepare the Duck.ai Browser Tab

1. Open Chrome and navigate to `https://duck.ai` (or click **Open Duck.ai** in the extension popup).
2. If visiting for the first time, click **I Agree** / **Get Started** to accept DuckDuckGo's terms.
3. In the model selector dropdown in the Duck.ai header, select **GPT-6 Luna**.
4. Leave the tab open in your browser.

### Step 3: Connect Extension

1. Click the extension toolbar icon.
2. The popup should indicate:
   - **Backend Badge**: `Connected` (Green)
   - **Duck.ai Tab**: `Ready` (Green)
   - **Detected Model**: `GPT-6 Luna` (Blue)
   - **Job Status**: `Idle`

---

## API Reference & Usage Examples

### 1. Health Check (`GET /healthz`)

```bash
curl -s http://127.0.0.1:8787/healthz
```

Example Response:
```json
{
  "status": "ok",
  "version": "1.0.0",
  "extension_connected": true,
  "duck_tab_found": true,
  "detected_model": "GPT-6 Luna",
  "auth_required": false,
  "rate_limited": false,
  "current_state": "ready",
  "active_queue_size": 0,
  "details": "Duck.ai tab ready"
}
```

### 2. List Models (`GET /v1/models`)

```bash
curl -s http://127.0.0.1:8787/v1/models \
  -H "Authorization: Bearer YOUR_DUCK_BRIDGE_API_KEY"
```

### 3. Non-Streaming Chat Completion (`POST /v1/chat/completions`)

```bash
curl -s http://127.0.0.1:8787/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_DUCK_BRIDGE_API_KEY" \
  -d '{
    "model": "gpt-6-luna",
    "messages": [
      {"role": "system", "content": "You are a helpful Python expert."},
      {"role": "user", "content": "Explain list comprehensions in 2 sentences."}
    ],
    "stream": false
  }'
```

Response:
```json
{
  "id": "chatcmpl-e28a50b4...",
  "object": "chat.completion",
  "created": 1729000000,
  "model": "gpt-6-luna",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "List comprehensions provide a concise way to create lists..."
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 32,
    "completion_tokens": 28,
    "total_tokens": 60,
    "is_estimated": true,
    "estimation_note": "Estimated character count approximation (4 chars/token)"
  }
}
```

### 4. Streaming Chat Completion (`stream: true`)

```bash
curl -N http://127.0.0.1:8787/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_DUCK_BRIDGE_API_KEY" \
  -d '{
    "model": "gpt-6-luna",
    "messages": [
      {"role": "user", "content": "Write a short poem about rubber ducks."}
    ],
    "stream": true
  }'
```

---

## 9Router Integration Guide

See [docs/9router-setup.md](file:///Users/erfan/Projects/duck-ai/docs/9router-setup.md) for full screenshots and detailed instructions.

### Summary:
1. Open 9Router Dashboard at `http://127.0.0.1:20128/dashboard`.
2. Go to **Providers** → **Add Provider** → **OpenAI Compatible**.
3. Set **Base URL**: `http://127.0.0.1:8787/v1`
4. Set **Provider Name**: `Duck.ai GPT-6 Luna`
5. Under Connections, add an account with your `DUCK_BRIDGE_API_KEY`.
6. Add Model: `gpt-6-luna`.

---

## Running Automated Tests

Run the complete backend test suite (unit tests and integration tests with mock extension):

```bash
./scripts/test.sh
# Or using make:
make test
```

The tests cover:
- Bearer API key authentication & rejection of invalid tokens
- Model discovery & metadata
- Multi-turn conversation transcript formatting
- Rejection of multimodal & tool-calling requests
- Streaming SSE chunk generation
- Request queue depth & timeout enforcement
- Full mock extension end-to-end integration (both streaming & non-streaming)
- Rate limit detection & error propagation (HTTP 429)
- UI change detection & error propagation (HTTP 502)
- Extension disconnection handling (HTTP 503)
- Conversion of captured Duck.ai answers to Markdown (needs a Chromium-based browser; skipped if none is found, or set `CHROME_BIN`)

---

## Known Limitations & Honest Compatibility

- **No Tool / Function Calling**: Duck.ai's browser UI does not support function calling or schema enforcement. Requests with `tools` or `functions` are rejected with HTTP 400 (`unsupported_feature`).
- **No Multimodal Inputs**: Images, audio, and attachments are not supported; requests must be pure text.
- **Estimated Usage Metrics**: Because Duck.ai does not return token counts, usage numbers are estimated based on character length (`len(text) // 4`).
- **Single Active Request**: Because browser tabs execute sequentially, concurrent requests queue asynchronously and execute one at a time.
- **Daily Usage Limits**: Duck.ai's free tier has an anonymous daily limit resetting at midnight UTC. The bridge respects this limit and returns HTTP 429 (`duck_rate_limited`).

---

## Troubleshooting & Diagnostics

See [docs/troubleshooting.md](file:///Users/erfan/Projects/duck-ai/docs/troubleshooting.md) for detailed diagnostics.
- Check `/healthz` for current operational state.
- Open extension popup and click **Diagnostics** to inspect DOM state.
- Check `extension/src/content/markdown.js` if links, code or formatting in answers look wrong.
- Check `selectors.js` in `extension/src/shared/selectors.js` if Duck.ai updates its layout.

---

## Security & Privacy

See [docs/security.md](file:///Users/erfan/Projects/duck-ai/docs/security.md).
- **Loopback Only**: Exclusively bound to `127.0.0.1`.
- **Sanitized Logs**: Never logs authorization keys, cookies, or prompt content.
- **Zero Credential Collection**: You never enter passwords or browser cookies into the backend.
