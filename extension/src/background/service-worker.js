/**
 * Chrome Manifest V3 Background Service Worker
 *
 * Connects to the local FastAPI backend via WebSocket and relays jobs
 * to the active Duck.ai browser tab content script.
 */

const DEFAULT_CONFIG = {
  backendWsUrl: 'ws://127.0.0.1:8787/ws/extension',
  authSecret: 'ext-secret-local-dev',
  targetModel: 'gpt-6-luna'
};

let websocket = null;
let reconnectTimer = null;
let reconnectDelayMs = 2000;
let isConnecting = false;

let state = {
  backendConnected: false,
  tabFound: false,
  detectedModel: null,
  authRequired: false,
  rateLimited: false,
  currentJobId: null,
  lastError: null
};

// Retrieve configuration from local storage
async function getConfig() {
  const data = await chrome.storage.local.get(['duck_bridge_ws_url', 'duck_bridge_auth_secret']);
  return {
    backendWsUrl: data.duck_bridge_ws_url || DEFAULT_CONFIG.backendWsUrl,
    authSecret: data.duck_bridge_auth_secret || DEFAULT_CONFIG.authSecret
  };
}

// Find an existing Duck.ai tab or query matching tabs
async function findDuckAiTab() {
  const tabs = await chrome.tabs.query({
    url: ['https://duck.ai/*', 'https://duckduckgo.com/aichat*']
  });
  if (!tabs || tabs.length === 0) return null;
  // Prioritize active tab, then non-discarded tab
  return tabs.find(t => t.active) || tabs.find(t => !t.discarded) || tabs[0];
}

// Ensure content script is running in the tab; if not, dynamically inject it
async function ensureContentScriptInjected(tabId) {
  try {
    const res = await chrome.tabs.sendMessage(tabId, { type: "CHECK_STATUS" });
    if (res) return true;
  } catch (e) {
    try {
      await chrome.scripting.executeScript({
        target: { tabId: tabId },
        files: ['src/content/duckai-automation.js']
      });
      await new Promise(r => setTimeout(r, 200));
      return true;
    } catch (injectErr) {
      console.warn("[DuckBridge] Failed to dynamically inject content script:", injectErr);
      return false;
    }
  }
  return true;
}

// Establish authenticated WebSocket connection to the local backend
async function connectToBackend() {
  if (isConnecting || (websocket && websocket.readyState === WebSocket.OPEN)) {
    return;
  }

  isConnecting = true;
  const config = await getConfig();

  let wsUrl = config.backendWsUrl;
  if (config.authSecret) {
    const separator = wsUrl.includes('?') ? '&' : '?';
    wsUrl += `${separator}token=${encodeURIComponent(config.authSecret)}`;
  }

  try {
    if (websocket) {
      try { websocket.close(); } catch (e) {}
    }

    websocket = new WebSocket(wsUrl);

    websocket.onopen = async () => {
      isConnecting = false;
      state.backendConnected = true;
      state.lastError = null;
      reconnectDelayMs = 2000;
      console.log("[DuckBridge] Connected to backend WebSocket");

      // Check current tab status and report to backend
      await reportStatusToBackend();
    };

    websocket.onmessage = async (event) => {
      try {
        const message = JSON.parse(event.data);
        handleBackendMessage(message);
      } catch (err) {
        console.error("[DuckBridge] Failed to parse backend message:", err);
      }
    };

    websocket.onclose = (event) => {
      isConnecting = false;
      state.backendConnected = false;
      console.log(`[DuckBridge] WebSocket closed (code: ${event.code}). Reconnecting in ${reconnectDelayMs}ms...`);
      scheduleReconnect();
    };

    websocket.onerror = (err) => {
      isConnecting = false;
      state.backendConnected = false;
      state.lastError = "WebSocket connection failed. Ensure backend is running.";
    };

  } catch (err) {
    isConnecting = false;
    state.backendConnected = false;
    state.lastError = String(err);
    scheduleReconnect();
  }
}

function scheduleReconnect() {
  if (reconnectTimer) clearTimeout(reconnectTimer);
  reconnectTimer = setTimeout(() => {
    reconnectDelayMs = Math.min(reconnectDelayMs * 1.5, 30000);
    connectToBackend();
  }, reconnectDelayMs);
}

// Send message to backend WebSocket if connected
function sendToBackend(message) {
  if (websocket && websocket.readyState === WebSocket.OPEN) {
    websocket.send(JSON.stringify(message));
  }
}

// Report current extension and tab health status to backend
async function reportStatusToBackend() {
  const tab = await findDuckAiTab();
  state.tabFound = !!tab;

  if (tab && tab.id) {
    await ensureContentScriptInjected(tab.id);
    try {
      const response = await chrome.tabs.sendMessage(tab.id, { type: "CHECK_STATUS" });
      if (response) {
        state.detectedModel = response.detected_model;
        state.authRequired = response.auth_required;
        state.rateLimited = response.rate_limited;
      }
    } catch (e) {
      // Content script may still be loading
    }
  }

  sendToBackend({
    type: "STATUS_UPDATE",
    payload: {
      tab_found: state.tabFound,
      detected_model: state.detectedModel,
      auth_required: state.authRequired,
      rate_limited: state.rateLimited,
      details: state.tabFound ? "Duck.ai tab ready" : "No open Duck.ai tab found"
    }
  });
}

// Handle incoming messages from backend
async function handleBackendMessage(message) {
  const type = message.type;
  const payload = message.payload || {};

  if (type === "PING") {
    sendToBackend({ type: "PONG", timestamp: Date.now() });
    await reportStatusToBackend();
  }

  else if (type === "START_JOB") {
    const { request_id, prompt, model } = payload;
    state.currentJobId = request_id;

    const tab = await findDuckAiTab();
    if (!tab || !tab.id) {
      sendToBackend({
        type: "JOB_ERROR",
        payload: {
          request_id: request_id,
          code: "extension_disconnected",
          message: "No open Duck.ai tab found to execute request."
        }
      });
      state.currentJobId = null;
      return;
    }

    try {
      await ensureContentScriptInjected(tab.id);
      await chrome.tabs.sendMessage(tab.id, {
        type: "EXECUTE_JOB",
        payload: { request_id, prompt, model }
      });
    } catch (err) {
      sendToBackend({
        type: "JOB_ERROR",
        payload: {
          request_id: request_id,
          code: "browser_job_failed",
          message: `Failed to communicate with Duck.ai tab content script: ${err.message}`
        }
      });
      state.currentJobId = null;
    }
  }

  else if (type === "CANCEL_JOB") {
    const { request_id } = payload;
    const tab = await findDuckAiTab();
    if (tab && tab.id) {
      try {
        await chrome.tabs.sendMessage(tab.id, {
          type: "CANCEL_JOB",
          payload: { request_id }
        });
      } catch (e) {}
    }
    if (state.currentJobId === request_id) {
      state.currentJobId = null;
    }
  }
}

// Listen for messages from content scripts and popup UI
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const type = message.type;
  const payload = message.payload || {};

  if (type === "JOB_CHUNK" || type === "JOB_COMPLETE" || type === "JOB_ERROR") {
    if (type === "JOB_COMPLETE" || type === "JOB_ERROR") {
      state.currentJobId = null;
      if (type === "JOB_ERROR") {
        state.lastError = payload.message || "Job error";
      }
    }
    sendToBackend(message);
    sendResponse({ forwarded: true });
    return true;
  }

  if (type === "STATUS_UPDATE") {
    state.detectedModel = payload.detected_model;
    state.authRequired = payload.auth_required;
    state.rateLimited = payload.rate_limited;
    sendToBackend(message);
    sendResponse({ received: true });
    return true;
  }

  if (type === "GET_STATE") {
    sendResponse({
      ...state,
      wsUrl: DEFAULT_CONFIG.backendWsUrl
    });
    return true;
  }

  if (type === "RECONNECT") {
    reconnectDelayMs = 1000;
    connectToBackend();
    sendResponse({ reconnecting: true });
    return true;
  }

  if (type === "OPEN_DUCK_AI") {
    chrome.tabs.create({ url: 'https://duck.ai' });
    sendResponse({ opened: true });
    return true;
  }
});

// Periodic heartbeat & tab check
setInterval(async () => {
  await reportStatusToBackend();
}, 10000);

// Auto-inject into existing Duck.ai tabs on extension install or update
chrome.runtime.onInstalled.addListener(async () => {
  const tabs = await chrome.tabs.query({
    url: ['https://duck.ai/*', 'https://duckduckgo.com/aichat*']
  });
  for (const tab of tabs) {
    if (tab.id) {
      await ensureContentScriptInjected(tab.id);
    }
  }
});

// Initialize connection on extension start
connectToBackend();

