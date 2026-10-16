/**
 * Duck.ai DOM Automation Content Script
 *
 * Runs inside Duck.ai tabs to control the visible UI:
 * - Checks onboarding / terms
 * - Verifies / selects GPT-6 Luna
 * - Inputs serialized conversation prompt
 * - Submits and observes incremental streaming output
 * - Detects completion, errors, and usage limits
 */

// Centralized selectors inline for content script self-containment
const SELECTORS = {
  modelPickerButton: [
    'button[data-testid="model-picker-button"]',
    'button[aria-label*="model" i]',
    'button[aria-label*="Change default model" i]'
  ],
  modelOptionLuna: [
    '[data-testid="model-picker-row-gpt-6-luna"]',
    '[role="menuitemradio"][data-testid*="gpt-6-luna"]',
    '[role="menuitemradio"]:has(span:contains("GPT-6"))',
    '[role="menuitemradio"]'
  ],
  chatTextarea: [
    'textarea[name="user-prompt"]',
    '[data-testid="duckai-chat-input"] textarea',
    'textarea[placeholder*="Ask" i]',
    'textarea'
  ],
  sendButton: [
    'button[aria-label="Send"]',
    'button[aria-label="Ask"]',
    '[data-testid="duckai-chat-input"] button[variant="primary"]',
    '[data-testid="duckai-chat-input"] button[type="submit"]'
  ],
  stopButton: [
    'button[aria-label="Stop generating"]',
    '[data-testid="duckai-chat-input"] button[aria-label*="Stop" i]'
  ],
  activeResponse: [
    '[data-activeresponse="true"]',
    '[data-activeresponse]'
  ],
  onboardingAgreeButton: [
    '[data-testid="DUCKAI_ONBOARDING_AGREE"]',
    'button:has-text("I Agree")',
    'button:has-text("Get Started")'
  ],
  usageLimitBanner: [
    '[data-testid="UsageLimitBanner"]',
    '[data-testid="UsageLimitModelSwitchNotification"]',
    '[data-testid="image-generation-limit-message"]'
  ],
  newChatButton: [
    'button[aria-label="New Chat"]',
    'button[aria-label="New chat"]',
    'button[aria-label*="New Chat" i]'
  ]
};

function queryFallback(selectors, root = document) {
  if (!Array.isArray(selectors)) selectors = [selectors];
  for (const selector of selectors) {
    try {
      if (selector.includes(':has-text(') || selector.includes(':contains(')) {
        const match = selector.match(/:(?:has-text|contains)\(["']?([^"']+)["']?\)/);
        const textToFind = match ? match[1].toLowerCase() : "";
        const baseTag = selector.split(':')[0] || "*";
        const candidates = root.querySelectorAll(baseTag);
        for (const el of candidates) {
          if (el.textContent && el.textContent.toLowerCase().includes(textToFind)) {
            return el;
          }
        }
        continue;
      }
      const el = root.querySelector(selector);
      if (el) return el;
    } catch (e) {}
  }
  return null;
}

// Current active job state
let currentActiveJob = null;

function inspectStatus() {
  const onboardingBtn = queryFallback(SELECTORS.onboardingAgreeButton);
  const authRequired = !!onboardingBtn;

  const usageBanner = queryFallback(SELECTORS.usageLimitBanner);
  const rateLimited = !!usageBanner;

  const pickerBtn = queryFallback(SELECTORS.modelPickerButton);
  let detectedModel = null;
  if (pickerBtn && pickerBtn.textContent) {
    detectedModel = pickerBtn.textContent.trim();
  }

  const inputEl = queryFallback(SELECTORS.chatTextarea);
  const tabReady = !!inputEl && !authRequired;

  return {
    tab_found: true,
    tab_ready: tabReady,
    detected_model: detectedModel,
    auth_required: authRequired,
    rate_limited: rateLimited,
    active_job_id: currentActiveJob ? currentActiveJob.requestId : null
  };
}

async function ensureModelSelected(targetModel = "gpt-6-luna") {
  const pickerBtn = queryFallback(SELECTORS.modelPickerButton);
  if (!pickerBtn) {
    throw { code: "duck_ui_changed", message: "Model picker button not found in Duck.ai UI." };
  }

  const currentLabel = pickerBtn.textContent || "";
  if (currentLabel.toLowerCase().includes("luna") || currentLabel.toLowerCase().includes("gpt-6")) {
    return true; // Already selected
  }

  // Click picker to open model menu
  pickerBtn.click();
  await new Promise(r => setTimeout(r, 400));

  // Find GPT-6 Luna row
  const lunaOption = queryFallback(SELECTORS.modelOptionLuna);
  if (!lunaOption) {
    // Click picker again to close menu
    pickerBtn.click();
    throw {
      code: "unsupported_model",
      message: `GPT-6 Luna model option was not found in the Duck.ai model menu. Visible: ${pickerBtn.textContent}`
    };
  }

  lunaOption.click();
  await new Promise(r => setTimeout(r, 400));

  // Verify selection
  const updatedPicker = queryFallback(SELECTORS.modelPickerButton);
  const updatedLabel = updatedPicker ? updatedPicker.textContent || "" : "";
  if (!updatedLabel.toLowerCase().includes("luna") && !updatedLabel.toLowerCase().includes("gpt-6")) {
    throw {
      code: "duck_ui_changed",
      message: `Failed to confirm GPT-6 Luna selection. Current model shows: '${updatedLabel}'.`
    };
  }

  return true;
}

async function resetToNewChat() {
  const newChatBtn = queryFallback(SELECTORS.newChatButton);
  if (newChatBtn) {
    newChatBtn.click();
    await new Promise(r => setTimeout(r, 600));
  }
}

async function executePromptJob(requestId, prompt, targetModel) {
  if (currentActiveJob) {
    throw { code: "browser_job_failed", message: "Another browser job is currently active in this tab." };
  }

  currentActiveJob = {
    requestId,
    cancelled: false,
    observer: null
  };

  try {
    // 1. Check for terms / onboarding
    const onboardingBtn = queryFallback(SELECTORS.onboardingAgreeButton);
    if (onboardingBtn) {
      try {
        onboardingBtn.click();
        await new Promise(r => setTimeout(r, 500));
      } catch (e) {
        throw { code: "duck_auth_required", message: "Please manually accept Duck.ai terms in the open tab." };
      }
    }

    // 2. Check for existing usage limit banner
    const usageBanner = queryFallback(SELECTORS.usageLimitBanner);
    if (usageBanner) {
      throw { code: "duck_rate_limited", message: "Duck.ai usage limit or cooldown banner is currently active." };
    }

    // 3. Reset to new chat for prompt isolation
    await resetToNewChat();

    // 4. Ensure GPT-6 Luna is active
    await ensureModelSelected(targetModel);

    // 5. Locate chat input textarea
    const textarea = queryFallback(SELECTORS.chatTextarea);
    if (!textarea) {
      throw { code: "duck_ui_changed", message: "Could not find prompt textarea in Duck.ai chat interface." };
    }

    // Populate prompt using React synthetic event setter
    textarea.focus();
    const valueSetter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set;
    if (valueSetter) {
      valueSetter.call(textarea, prompt);
    } else {
      textarea.value = prompt;
    }
    textarea.dispatchEvent(new Event('input', { bubbles: true }));
    textarea.dispatchEvent(new Event('change', { bubbles: true }));

    await new Promise(r => setTimeout(r, 300));

    // 6. Submit prompt
    const sendBtn = queryFallback(SELECTORS.sendButton);
    if (sendBtn && !sendBtn.disabled) {
      sendBtn.click();
    } else {
      // Fallback: simulate Enter key press
      textarea.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
      textarea.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
    }

    // 7. Wait for generation to start and observe incremental text
    await observeStreamingResponse(requestId);

  } catch (err) {
    const errorCode = err.code || "browser_job_failed";
    const errorMessage = err.message || String(err);
    chrome.runtime.sendMessage({
      type: "JOB_ERROR",
      payload: {
        request_id: requestId,
        code: errorCode,
        message: errorMessage
      }
    });
  } finally {
    if (currentActiveJob && currentActiveJob.observer) {
      currentActiveJob.observer.disconnect();
    }
    currentActiveJob = null;
  }
}

async function observeStreamingResponse(requestId) {
  // Wait up to 15s for the response container to appear or stop button to show
  const startTime = Date.now();
  let activeContainer = null;
  let seenText = "";
  let lastSentLength = 0;

  // Poll briefly until generation starts
  while (Date.now() - startTime < 15000) {
    if (currentActiveJob?.cancelled) return;

    // Check if usage limit banner appeared
    if (queryFallback(SELECTORS.usageLimitBanner)) {
      throw { code: "duck_rate_limited", message: "Duck.ai usage limit triggered upon prompt submission." };
    }

    // Look for active response container
    activeContainer = queryFallback(SELECTORS.activeResponse);
    if (activeContainer) {
      break;
    }

    // Check if stop button is present (indicates streaming has started)
    if (queryFallback(SELECTORS.stopButton)) {
      // Get the latest assistant message element
      const allMessages = document.querySelectorAll('[data-testid="user-message"], [data-activeresponse]');
      activeContainer = queryFallback(SELECTORS.activeResponse) || document.body;
      break;
    }

    await new Promise(r => setTimeout(r, 200));
  }

  if (!activeContainer) {
    throw { code: "duck_ui_changed", message: "Generation did not start within 15 seconds." };
  }

  // Function to extract text cleanly from the assistant response
  const extractText = () => {
    // Search for active response container if it moved
    const container = queryFallback(SELECTORS.activeResponse) || activeContainer;
    if (!container) return seenText;

    // Filter out toolbar buttons or feedback prompts inside the container
    const cloned = container.cloneNode(true);
    cloned.querySelectorAll('button, [data-message-actions], [data-testid="feedback-prompt"]').forEach(el => el.remove());

    return (cloned.textContent || "").trim();
  };

  // Set up MutationObserver on container or body
  await new Promise((resolve, reject) => {
    let checkInterval = null;
    let idleStreak = 0;

    const onTextUpdate = () => {
      if (currentActiveJob?.cancelled) {
        cleanup();
        return;
      }

      const currentText = extractText();
      if (currentText.length > lastSentLength) {
        const delta = currentText.slice(lastSentLength);
        lastSentLength = currentText.length;
        seenText = currentText;

        chrome.runtime.sendMessage({
          type: "JOB_CHUNK",
          payload: {
            request_id: requestId,
            delta: delta
          }
        });
      }
    };

    const cleanup = () => {
      if (currentActiveJob?.observer) {
        currentActiveJob.observer.disconnect();
      }
      if (checkInterval) {
        clearInterval(checkInterval);
      }
    };

    currentActiveJob.observer = new MutationObserver(() => {
      onTextUpdate();
    });

    const targetToObserve = queryFallback(SELECTORS.activeResponse) || document.body;
    currentActiveJob.observer.observe(targetToObserve, {
      childList: true,
      subtree: true,
      characterData: true
    });

    // Poller to detect completion when stop button disappears and text settles
    checkInterval = setInterval(() => {
      if (currentActiveJob?.cancelled) {
        cleanup();
        resolve();
        return;
      }

      onTextUpdate();

      const stopBtn = queryFallback(SELECTORS.stopButton);
      const activeResp = queryFallback(SELECTORS.activeResponse);
      const isGenerating = !!stopBtn || (activeResp && activeResp.getAttribute("data-activeresponse") === "true");

      if (!isGenerating && seenText.length > 0) {
        idleStreak++;
        if (idleStreak >= 3) { // 3 consecutive ticks (~600ms) with no stop button and stable text
          cleanup();
          chrome.runtime.sendMessage({
            type: "JOB_COMPLETE",
            payload: {
              request_id: requestId,
              full_text: seenText,
              finish_reason: "stop"
            }
          });
          resolve();
        }
      } else {
        idleStreak = 0;
      }
    }, 200);
  });
}

// Listen for messages from background script
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.type === "CHECK_STATUS") {
    sendResponse(inspectStatus());
    return true;
  }

  if (message.type === "EXECUTE_JOB") {
    const { request_id, prompt, model } = message.payload;
    executePromptJob(request_id, prompt, model);
    sendResponse({ started: true });
    return true;
  }

  if (message.type === "CANCEL_JOB") {
    const { request_id } = message.payload;
    if (currentActiveJob && currentActiveJob.requestId === request_id) {
      currentActiveJob.cancelled = true;
      const stopBtn = queryFallback(SELECTORS.stopButton);
      if (stopBtn) stopBtn.click();
    }
    sendResponse({ cancelled: true });
    return true;
  }
});

// Periodic heartbeat / status broadcast to background
setInterval(() => {
  try {
    const status = inspectStatus();
    chrome.runtime.sendMessage({
      type: "STATUS_UPDATE",
      payload: status
    });
  } catch (e) {}
}, 5000);
