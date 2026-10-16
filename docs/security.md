# Security and Privacy Architecture

This document outlines the security controls, data handling, and threat model of the Duck.ai GPT-6 Luna Bridge.

---

## 1. Intended Use and Threat Model

This software is designed exclusively for **local personal use on the same machine**:
- The API backend binds only to the loopback interface (`127.0.0.1`).
- The Chrome extension communicates strictly via local WebSocket (`ws://127.0.0.1:8787/ws/extension`).
- No ports are forwarded, and no remote services or telemetry beacons are contacted.

> [!WARNING]
> Do NOT expose `DUCK_BRIDGE_PORT` to the public internet or local area network.
> The bridge lacks enterprise-grade rate-limiting, TLS termination, or multi-tenant authorization.

---

## 2. Authentication & Secrets Management

The bridge enforces two separate, independently generated credentials:

### 1. `DUCK_BRIDGE_API_KEY`
- Used by OpenAI-compatible API clients (e.g. 9Router, curl, SDKs).
- Passed via `Authorization: Bearer <key>`.
- Compared in constant time (`secrets.compare_digest`) to prevent timing side-channel attacks.

### 2. `EXTENSION_AUTH_SECRET`
- Used by the Chrome extension to authenticate to the local WebSocket endpoint (`/ws/extension?token=...`).
- Prevents malicious local processes or browser tabs from spoofing extension messages or hijacking prompts.

### Ephemeral Secret Generation
If secrets are not provided in `.env`, the backend automatically generates cryptographically strong random keys (`secrets.token_hex(16)`) on startup and logs them in the terminal.

---

## 3. Privacy & Sanitization

### Prompt and Completion Privacy
- Routine application logs **never** record authorization tokens, request headers, full user prompts, or generated answers.
- Only request IDs, token count approximations, and operational event codes are logged.

### Duck.ai Anonymity
- Duck.ai strips user IP addresses and metadata before forwarding prompts to model providers.
- Conversations are governed by DuckDuckGo's Zero Data Retention (ZDR) agreement with model vendors.
- Conversations are not used for AI model training.
- The extension does not access, store, or transmit Duck.ai session cookies, passwords, or account credentials.

---

## 4. Resource Protection & Defensive Limits

- **Loopback Enforcement**: Prevents accidental binding to public interfaces (`0.0.0.0`).
- **Bounded Queue**: Enforces `QUEUE_MAX_SIZE` (default: 50) and returns HTTP 429 when saturated.
- **Single Browser Execution**: Enforces `asyncio.Semaphore(1)` so only one browser tab job runs at a time, eliminating concurrency race conditions.
- **Payload Limits**: Rejects requests exceeding `MAX_PROMPT_CHARS` (default: 32,000 characters).
- **Timeouts**: Enforces `REQUEST_TIMEOUT_SECONDS` (default: 180s) to reclaim resources if browser tabs hang.
