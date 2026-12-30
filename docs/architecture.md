# System Architecture

The Duck.ai Bridge consists of two independently runnable, loosely coupled components communicating exclusively over local loopback (`127.0.0.1`).

```
+---------------------------+
|  API Client (e.g. 9Router)|
+-------------+-------------+
              | HTTP (OpenAI /v1 API)
              v
+-------------------------------------------------------+
|  Component B: Python Local Backend (FastAPI)          |
|  - Auth & Bearer Token Validation                     |
|  - OpenAI Chat Completions & SSE Streaming            |
|  - Bounded Request Queue & Semaphore (1 Job)          |
|  - Transcript Serializer (Context & History)          |
|  - WebSocket Manager (/ws/extension)                  |
+---------------------------+---------------------------+
                            | Authenticated WebSocket (JSON-RPC)
                            v
+-------------------------------------------------------+
|  Component A: Chrome Manifest V3 Extension            |
|  - Service Worker: Tab Lifecycle & Job Router         |
|  - Content Script: DOM Automation on duck.ai          |
|  - Model Verifier: Ensures requested model is active  |
|  - MutationObserver: Incremental text delta streamer  |
|  - Status & Diagnostics Popup UI                      |
+---------------------------+---------------------------+
                            | Visible DOM Controls
                            v
+-------------------------------------------------------+
|  Duck.ai Browser Tab (User-Authenticated)             |
|  - Privacy-preserving Zero-Retention LLM              |
|  - Selected chat model                                |
+-------------------------------------------------------+
```

---

## Component A: Chrome Manifest V3 Extension

### Responsibilities
- **Lifecycle Management**: The background service worker monitors the existence of Duck.ai tabs (`https://duck.ai/*` or `https://duckduckgo.com/aichat*`).
- **Authenticated Channel**: Maintains a resilient WebSocket connection with exponential backoff to `ws://127.0.0.1:8787/ws/extension?token=...`.
- **DOM Automation**:
  1. Opens the picker, selects `[data-testid="model-picker-row-<model>"]` and confirms it is checked. Does the same for the mode, which is Fast by default. Fails if either is unavailable.
  2. Creates a clean new chat for request isolation.
  3. Fills prompt into `textarea[name="user-prompt"]` and clicks submit.
  4. Attaches a `MutationObserver` to `[data-activeresponse="true"]` to stream incremental deltas.
  5. Converts the answer's HTML to Markdown (`content/markdown.js`), leaving out search and reasoning activity and adding a Sources list for web searches.
  6. Detects completion when the stop button disappears and text stabilizes.
  7. Detects rate limits (`[data-testid="UsageLimitBanner"]`) and emits structured events.

---

## Component B: Python Local API Backend

### Responsibilities
- **Local Bind**: Exclusively binds to `127.0.0.1` by default to avoid external network exposure.
- **API Authentication**: Requires `Authorization: Bearer <DUCK_BRIDGE_API_KEY>`.
- **OpenAI Compliance**:
  - `GET /healthz`: Detailed diagnostic health state.
  - `GET /v1/models`: Standard model list with the expected cost of each model.
  - `GET /v1/usage`: Today's requests, estimated tokens and expected cost, in total, by model and for each recent request.
  - `POST /v1/chat/completions`: Supports streaming (`stream: true`) and non-streaming.
- **Request Queue Manager**: Bounded FIFO queue with `asyncio.Semaphore(1)` ensuring safe, sequential browser execution without prompt cross-contamination.
- **Transcript Serializer**: Merges multi-turn OpenAI messages (system instructions, user messages, assistant responses) into a unified context prompt for Duck.ai's single-turn input.
- **Model Catalog** (`model_catalog.py`): Maps API model names to Duck.ai's, with each model's modes and published cost level, and keeps today's usage in memory.
- **Agent Mode** (`agent_tools.py`, off by default): Describes the client's tools in the prompt and converts the model's `tool_call` blocks to OpenAI tool calls. Asks for independent actions to be combined in one reply, to use fewer requests. The client runs the tools; the backend never does.

---

## Internal WebSocket Protocol Specification

All communication between the backend and extension is structured JSON:

### Backend -> Extension Messages

| Type | Payload | Description |
|---|---|---|
| `START_JOB` | `{ request_id, prompt, model, mode }` | Dispatches a prompt execution to the active tab. |
| `CANCEL_JOB` | `{ request_id }` | Aborts ongoing generation and clicks stop. |
| `PING` | `{ timestamp }` | Liveness heartbeat check. |

### Extension -> Backend Messages

| Type | Payload | Description |
|---|---|---|
| `STATUS_UPDATE` | `{ tab_found, detected_model, auth_required, rate_limited, details }` | Reports tab presence and active state. |
| `JOB_CHUNK` | `{ request_id, delta }` | Emits newly generated incremental text. |
| `JOB_COMPLETE` | `{ request_id, full_text, finish_reason }` | Signals response completion. |
| `JOB_ERROR` | `{ request_id, code, message }` | Reports failures (e.g. rate limit, selector error). |
| `PONG` | `{ timestamp }` | Heartbeat response. |
