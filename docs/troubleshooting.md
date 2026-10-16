# Troubleshooting Guide

This guide helps diagnose and resolve common issues with the Duck.ai GPT-6 Luna Bridge.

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
- Requests fail with `duck_ui_changed` ("Model picker button not found" or "Could not find prompt textarea").

### Resolution Steps
1. In the extension popup, click **Diagnostics** to view the current DOM inspection snapshot.
2. Check if Duck.ai updated its website layout or class names.
3. All DOM selectors are centralized in `extension/src/shared/selectors.js`.
4. Update the selector list in `selectors.js` and reload the unpacked extension in `chrome://extensions`.

---

## 6. HTTP 400 `unsupported_feature`

### Symptoms
- Client receives `Feature 'tools' is not supported...`.

### Explanation
- Autonomous coding agents or tool-calling frameworks often attempt to send `tools` or `functions`.
- Duck.ai's web UI does not support function calling or schema enforcement.
- Configure your client tool to operate in direct chat/instruction mode without function calling.
