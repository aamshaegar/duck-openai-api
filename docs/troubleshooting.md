# Troubleshooting Guide

This guide helps diagnose and resolve common issues with the Duck.ai Bridge.

---

## 1. Extension Shows "Disconnected"

### Symptoms
- The extension popup displays a red `Disconnected` badge.
- Requests to `/v1/chat/completions` return HTTP 503 `extension_disconnected`.

### Resolution Steps
1. Verify the backend is running:
   ```bash
   curl http://127.0.0.1:8787/healthz
   ```
2. Verify the WebSocket URL and Secret in the extension:
   - Click the extension icon -> click **Settings** (or right-click extension -> Options).
   - Ensure **Backend WebSocket URL** is set to `ws://127.0.0.1:8787/ws/extension`.
   - Ensure **Extension Authentication Secret** matches the `EXTENSION_AUTH_SECRET` displayed in your backend terminal output or set in `.env`.
   - Click **Save Settings**, then click **Reconnect** in the popup.

---

## 2. Extension Shows "Tab Missing"

### Symptoms
- Backend healthz shows `extension_connected_no_tab`.
- The popup displays `Duck.ai Tab: Tab Missing`.

### Resolution Steps
1. Click the **Open Duck.ai** button in the extension popup (or manually navigate to `https://duck.ai`).
2. Keep the tab open in your browser window. You can minimize or background the window, but do not close the tab.
3. Refresh the Duck.ai tab once if the content script was not injected on initial load.

---

## 3. "Terms / Auth Needed" State

### Symptoms
- `/healthz` returns `waiting_for_manual_auth`.
- Extension popup shows `Terms / Auth Needed`.

### Resolution Steps
1. Switch to your open Duck.ai tab.
2. Duck.ai requires first-time visitors to click **I Agree** or **Get Started** to accept their terms.
3. Complete any visible interactive prompt in the browser. Once accepted, the extension will automatically switch to `Ready`.

---

## 4. `duck_rate_limited` (HTTP 429)

### Symptoms
- Responses return `{"error": {"code": "duck_rate_limited", ...}}`.
- The popup displays `Duck.ai Tab: Rate Limited`.

### Explanation
- Duck.ai's free tier provides an anonymous daily token quota that resets at midnight UTC.
- When this limit is reached, Duck.ai displays a warning banner (`UsageLimitBanner`).

### Resolution Steps
- The bridge honestly stops prompt submissions when the limit is reached.
- Do not attempt to evade or bypass the quota.
- Wait for the daily reset (midnight UTC) or consider subscribing to DuckDuckGo Plus/Pro if you need higher limits.
- If using a shared VPN IP address that triggered an early IP-level cap, try switching VPN servers or disabling the VPN.

---

## 5. `duck_ui_changed` (HTTP 502)

### Symptoms
- Requests fail with `duck_ui_changed` ("Could not open Duck.ai's model picker", "Duck.ai did not switch to ..." or "Could not find prompt textarea").

### Resolution Steps
1. In the extension popup, click **Diagnostics** to view the current DOM inspection snapshot.
2. Check if Duck.ai updated its website layout or class names.
3. DOM selectors are in `extension/src/shared/selectors.js`. Model and mode selection is in `extension/src/content/model-picker.js`.
4. Update the selector list in `selectors.js` and reload the unpacked extension in `chrome://extensions`.

---

## 6. HTTP 400 `unsupported_feature`

### Symptoms
- Client receives `Feature 'tools' is not supported...`.

### Resolution Steps
- To use tools, such as Continue's Agent mode, start the bridge with `make agent` or set `AGENT_MODE=true` in `.env`.
- Otherwise, use your client's chat mode.
- Older `functions` requests and JSON Schema outputs are not supported in either mode.

---

## 7. `duck_model_unavailable` or `duck_mode_unavailable` (HTTP 400)

### Symptoms
- Client receives `Duck.ai does not offer '...' in this tab` or `Duck.ai does not offer '...' mode`.

### Explanation
- The bridge never answers with a different model or a costlier mode than the one requested.
- Some models need Duck.ai Plus or Pro, and `:extended` needs Pro. Mistral and gpt-oss have no modes.

### Resolution Steps
- Use one of the models listed in the error, or remove `:reasoning` or `:extended` from the model name.
- If the model is missing after an update of Duck.ai, its name may have changed. Update `backend/app/model_catalog.py`, or select the model in the tab and use `duck-selected`.

---

## 8. The Daily Limit Is Reached Too Soon

- Run `make usage` to see the tokens and expected cost of each request today.
- Use an extra low cost model in Fast mode, which is the default.
- Start a new chat when you change topic. The whole conversation is sent with every message.
- In Agent mode, give one task at a time and name every file involved. Use Chat mode for questions.
