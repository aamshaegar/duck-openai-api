/**
 * Chrome Manifest V3 Background Service Worker
 *
 * Connects to the local FastAPI backend via WebSocket and relays jobs
 * to the visible Duck.ai browser tab content script.
 * Ensures a pristine, fresh chat session before every request.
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
let keepAliveTimer = null;

let state = {
  backendConnected: false,
  tabFound: false,
  detectedModel: null,
  authRequired: false,
  rateLimited: false,
  currentJobId: null,
  lastError: null
};

// Send diagnostic log to console and backend
function logDiag(message) {
  console.log("[DuckBridge SW]", message);
  sendToBackend({
    type: "LOG",
    payload: { level: "info", message: "[SW] " + message }
  });
}

// Retrieve configuration from local storage
async function getConfig() {
  const data = await chrome.storage.local.get(['duck_bridge_ws_url', 'duck_bridge_auth_secret']);
  return {
    backendWsUrl: data.duck_bridge_ws_url || DEFAULT_CONFIG.backendWsUrl,
    authSecret: data.duck_bridge_auth_secret || DEFAULT_CONFIG.authSecret
  };
}

// Wait for a tab to reach 'complete' loading status
function waitForTabLoaded(tabId, timeoutMs = 10000) {
  return new Promise((resolve) => {
    let timer = null;
    const listener = (updatedTabId, changeInfo) => {
      if (updatedTabId === tabId && changeInfo.status === 'complete') {
        chrome.tabs.onUpdated.removeListener(listener);
        if (timer) clearTimeout(timer);
        resolve(true);
      }
    };
    chrome.tabs.onUpdated.addListener(listener);
    timer = setTimeout(() => {
      chrome.tabs.onUpdated.removeListener(listener);
      resolve(false);
    }, timeoutMs);
  });
}

// Find an existing Duck.ai tab
async function findDuckAiTab() {
  const tabs = await chrome.tabs.query({
    url: ['https://duck.ai/*', 'https://duckduckgo.com/aichat*']
  });
  if (!tabs || tabs.length === 0) return null;
  // Prioritize active tab, then non-discarded tab
  return tabs.find(t => t.active) || tabs.find(t => !t.discarded) || tabs[0];
}

// Find existing Duck.ai tab or create a new one automatically
async function getOrCreateDuckAiTab() {
  let tab = await findDuckAiTab();
  if (!tab || !tab.id) {
    logDiag("No active Duck.ai tab found. Opening https://duck.ai/ ...");
    tab = await chrome.tabs.create({ url: 'https://duck.ai/', active: true });
    await waitForTabLoaded(tab.id, 10000);
    await new Promise(r => setTimeout(r, 600));
  }
  return tab;
}

// Ensure content script is running in the tab; dynamically inject if missing
async function ensureContentScriptInjected(tabId) {
  try {
    const res = await chrome.tabs.sendMessage(tabId, { type: "CHECK_STATUS" });
    if (res) return true;
  } catch (e) {
    try {
      await chrome.scripting.executeScript({
        target: { tabId: tabId },
        files: [
          'src/shared/selectors.js',
          'src/content/markdown.js',
          'src/content/model-picker.js',
          'src/content/duckai-automation.js'
        ]
      });
      await new Promise(r => setTimeout(r, 300));
      return true;
    } catch (injectErr) {
      logDiag("Failed to inject content script: " + injectErr.message);
      return false;
    }
  }
  return true;
}

// Reset tab to a guaranteed fresh new chat session with zero previous context
async function prepareFreshChatTab(tabId) {
  await ensureContentScriptInjected(tabId);
  try {
    const res = await chrome.tabs.sendMessage(tabId, { type: "ENSURE_FRESH_CHAT" });
    if (res && res.fresh) {
      logDiag("Tab is already fresh or was successfully reset via New Chat controls.");
      return true;
    }
  } catch (e) {
    logDiag("ENSURE_FRESH_CHAT check failed: " + e.message);
  }

  logDiag("Reloading Duck.ai tab to guarantee clean conversation state...");
  await chrome.tabs.reload(tabId);
  await waitForTabLoaded(tabId, 10000);
  await new Promise(r => setTimeout(r, 500));
  await ensureContentScriptInjected(tabId);
  return true;
}

// Keep service worker alive while processing requests (Chrome MV3 requirement)
function startKeepAlive() {
  stopKeepAlive();
  keepAliveTimer = setInterval(() => {
    chrome.storage.local.get(['_keepalive'], () => {});
    if (websocket && websocket.readyState === WebSocket.OPEN) {
      websocket.send(JSON.stringify({ type: "PONG", timestamp: Date.now() }));
    }
  }, 4000);
}

function stopKeepAlive() {
  if (keepAliveTimer) {
    clearInterval(keepAliveTimer);
    keepAliveTimer = null;
  }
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
      stopKeepAlive();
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
  } else {
    console.warn("[DuckBridge] WebSocket not open, could not send:", message.type);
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
    const { request_id, prompt, model, mode } = payload;
    state.currentJobId = request_id;
    startKeepAlive();
    logDiag(`START_JOB received for ${request_id}`);

    try {
      const tab = await getOrCreateDuckAiTab();
      if (!tab || !tab.id) {
        throw new Error("No Duck.ai tab available to execute request.");
      }

      // Guarantee clean session: open new chat so previous context does not affect results
      await prepareFreshChatTab(tab.id);

      logDiag(`Dispatching EXECUTE_JOB to tab ${tab.id}`);
      await chrome.tabs.sendMessage(tab.id, {
        type: "EXECUTE_JOB",
        payload: { request_id, prompt, model, mode }
      });

    } catch (err) {
      logDiag(`Failed to start job: ${err.message}`);
      sendToBackend({
        type: "JOB_ERROR",
        payload: {
          request_id: request_id,
          code: "browser_job_failed",
          message: `Tab automation error: ${err.message}`
        }
      });
      state.currentJobId = null;
      stopKeepAlive();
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
      stopKeepAlive();
    }
  }

  else if (type === "RELOAD_EXTENSION") {
    logDiag("Reloading extension runtime via backend request...");
    chrome.runtime.reload();
  }
}

// Listen for messages from content scripts and popup UI
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const type = message.type;
  const payload = message.payload || {};

  if (type === "LOG") {
    sendToBackend(message);
    sendResponse({ logged: true });
    return true;
  }

  if (type === "JOB_CHUNK" || type === "JOB_COMPLETE" || type === "JOB_ERROR") {
    logDiag(`Relaying ${type} for ${payload.request_id || 'unknown'}`);
    if (type === "JOB_COMPLETE" || type === "JOB_ERROR") {
      state.currentJobId = null;
      stopKeepAlive();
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
