/**
 * Duck.ai DOM Automation Content Script
 *
 * Runs inside Duck.ai tabs to control the visible UI:
 * - Checks and accepts onboarding / terms
 * - Verifies / selects GPT-6 Luna (with graceful fallback to default model)
 * - Guarantees fresh new chat sessions with zero prior context bleed
 * - Inputs conversation prompts using React 18 value tracker & native events
 * - Submits form and streams incremental deltas via MutationObserver
 * - Detects completion, errors, and rate limits
 */

(() => {
  // Prevent duplicate execution if re-injected
  if (window.__DUCKAI_BRIDGE_AUTOMATION_INITIALIZED__) {
    console.log("[DuckBridge Content] Already initialized in this tab.");
    return;
  }
  window.__DUCKAI_BRIDGE_AUTOMATION_INITIALIZED__ = true;

  // Forward diagnostics to service worker & backend logs
  function logDiag(message) {
    console.log("[DuckBridge Content]", message);
    try {
      chrome.runtime.sendMessage({
        type: "LOG",
        payload: { level: "info", message: "[Content] " + message }
      }).catch(() => {});
    } catch (e) {}
  }

  // Centralized selectors for Duck.ai DOM elements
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
      '[role="menuitemradio"]:has(span:contains("Luna"))',
      '[role="menuitemradio"]'
    ],
    chatTextarea: [
      'textarea[name="user-prompt"]',
      '[data-testid="duckai-chat-input"] textarea',
      'form[data-chat-footer="true"] textarea',
      'textarea[placeholder*="Ask" i]',
      'textarea'
    ],
    sendButton: [
      'button[aria-label="Send"]',
      'button[aria-label="Ask"]',
      '[data-testid="duckai-chat-input"] button[type="submit"]',
      'form[data-chat-footer="true"] button[type="submit"]',
      '[data-testid="duckai-chat-input"] button[variant="primary"]',
      'button[type="submit"]'
    ],
    stopButton: [
      'button[aria-label="Stop generating"]',
      'button[aria-label*="Stop generating" i]',
      'form[data-chat-footer="true"] button[aria-label*="Stop" i]',
      '[data-testid="duckai-chat-input"] button[aria-label*="Stop" i]'
    ],
    activeResponse: [
      'div[data-activeresponse="true"]',
      'div[data-activeresponse="active"]',
      '[data-activeresponse="true"]',
      '[data-activeresponse]'
    ],
    copyButton: [
      'button[data-copyairesponse="true"]',
      'button[aria-label*="copy" i]'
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
      'button[aria-label*="New Chat" i]',
      'button[aria-label="New"]',
      'button[data-testid="new-chat-button"]'
    ],
    deleteChatButton: [
      'button[aria-label*="Delete chat" i]',
      'button[aria-label*="Clear" i]',
      'button[aria-label*="delete-active-chat" i]'
    ],
    modalConfirmButton: [
      'button:has-text("Start New Chat")',
      'button:has-text("Delete")',
      'button:has-text("Clear")',
      'button:has-text("Confirm")',
      '[data-testid="modal-confirm"]'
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

  function isElementVisible(el) {
    if (!el) return false;
    try {
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 && rect.height === 0) return false;
      const style = window.getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
      return true;
    } catch (e) {
      return false;
    }
  }

  // Current active job reference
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

  // Ensure model selection (gracefully accepting active model if Luna is absent)
  async function ensureModelSelected(targetModel = "gpt-6-luna") {
    const pickerBtn = queryFallback(SELECTORS.modelPickerButton);
    if (!pickerBtn) {
      return true;
    }

    const currentLabel = (pickerBtn.textContent || "").trim();
    if (currentLabel.toLowerCase().includes("luna") || currentLabel.toLowerCase().includes("gpt-6")) {
      return true; // Already selected
    }

    // Open model selection menu
    pickerBtn.click();
    await new Promise(r => setTimeout(r, 350));

    // Look for GPT-6 Luna row
    const lunaOption = queryFallback(SELECTORS.modelOptionLuna);
    if (lunaOption) {
      lunaOption.click();
      await new Promise(r => setTimeout(r, 350));
      logDiag("Selected GPT-6 Luna model from menu");
    } else {
      // Close picker if not found; proceed with active model without breaking request
      pickerBtn.click();
      logDiag(`Target model option '${targetModel}' not visible in menu. Proceeding with active model: '${currentLabel}'`);
    }

    return true;
  }

  // Guarantee fresh new chat session with zero previous context
  async function ensureFreshChat() {
    const messages = document.querySelectorAll(
      '[data-testid="user-message"], [data-activeresponse], button[data-copyairesponse="true"]'
    );
    if (messages.length === 0) {
      logDiag("Chat is already fresh (0 messages in DOM).");
      return true;
    }

    logDiag(`Found ${messages.length} existing message elements, attempting to reset to new chat...`);

    // Attempt 1: Click "New Chat" button
    const newChatBtn = queryFallback(SELECTORS.newChatButton);
    if (newChatBtn) {
      newChatBtn.click();
      await new Promise(r => setTimeout(r, 350));

      const confirmBtn = queryFallback(SELECTORS.modalConfirmButton);
      if (confirmBtn) {
        confirmBtn.click();
        await new Promise(r => setTimeout(r, 350));
      }
    }

    // Attempt 2: Click "Delete Chat" button if messages remain
    const remainingAfterNew = document.querySelectorAll('[data-testid="user-message"], [data-activeresponse]');
    if (remainingAfterNew.length > 0) {
      const deleteBtn = queryFallback(SELECTORS.deleteChatButton);
      if (deleteBtn) {
        deleteBtn.click();
        await new Promise(r => setTimeout(r, 350));
        const confirmDelete = queryFallback(SELECTORS.modalConfirmButton);
        if (confirmDelete && confirmDelete !== deleteBtn) {
          confirmDelete.click();
          await new Promise(r => setTimeout(r, 350));
        }
      }
    }

    // Check if messages were completely cleared
    const stillHasMessages = document.querySelectorAll('[data-testid="user-message"], [data-activeresponse]');
    const isFresh = stillHasMessages.length === 0;
    logDiag(`Reset completed. Chat is fresh: ${isFresh}`);
    return isFresh;
  }

  // Robust prompt typing using native execCommand + React 18 valueTracker + direct React fiber invocation
  async function setPromptValue(textarea, promptText) {
    textarea.focus();
    textarea.select();

    // 1. Try standard execCommand to simulate native typing
    let execWorked = false;
    try {
      execWorked = document.execCommand('insertText', false, promptText);
    } catch (e) {
      execWorked = false;
    }

    // 2. Set native value & valueTracker
    if (!execWorked || textarea.value !== promptText) {
      const prototype = Object.getPrototypeOf(textarea);
      const nativeSetter = Object.getOwnPropertyDescriptor(prototype, 'value')?.set ||
                           Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set;
      if (nativeSetter) {
        nativeSetter.call(textarea, promptText);
      } else {
        textarea.value = promptText;
      }

      if (textarea._valueTracker) {
        textarea._valueTracker.setValue('');
      }

      textarea.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
      textarea.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
      try {
        textarea.dispatchEvent(new InputEvent('input', { bubbles: true, composed: true, data: promptText, inputType: 'insertText' }));
      } catch (e) {}
    }

    // 3. Directly invoke React onChange prop if available (bypasses synthetic event issues)
    const reactPropsKey = Object.keys(textarea).find(k => k.startsWith('__reactProps$'));
    if (reactPropsKey && textarea[reactPropsKey] && typeof textarea[reactPropsKey].onChange === 'function') {
      try {
        logDiag("Invoking React internal onChange prop directly...");
        textarea[reactPropsKey].onChange({
          target: textarea,
          currentTarget: textarea,
          preventDefault: () => {},
          stopPropagation: () => {}
        });
      } catch (e) {
        logDiag("Direct React onChange failed: " + e.message);
      }
    }
  }

  // Submit prompt via button, direct React onSubmit, form requestSubmit, or Enter key
  async function submitPrompt(textarea) {
    logDiag("Submitting prompt...");

    // Wait up to 1500ms for Send button to become enabled
    let sendBtn = null;
    const startWait = Date.now();
    while (Date.now() - startWait < 1500) {
      sendBtn = queryFallback(SELECTORS.sendButton);
      if (sendBtn && !sendBtn.disabled) break;
      await new Promise(r => setTimeout(r, 100));
    }

    // Priority 1: Enabled Send button click
    if (sendBtn && !sendBtn.disabled) {
      logDiag("Clicking active Send button...");
      sendBtn.click();
      return;
    }

    // Priority 2: Direct React form onSubmit invocation
    const form = textarea.closest('form') || document.querySelector('form[data-chat-footer="true"]');
    if (form) {
      const formPropsKey = Object.keys(form).find(k => k.startsWith('__reactProps$'));
      if (formPropsKey && form[formPropsKey] && typeof form[formPropsKey].onSubmit === 'function') {
        try {
          logDiag("Invoking React form onSubmit directly...");
          form[formPropsKey].onSubmit({
            preventDefault: () => {},
            stopPropagation: () => {},
            target: form,
            currentTarget: form
          });
          return;
        } catch (e) {
          logDiag("Direct React form onSubmit failed: " + e.message);
        }
      }

      // Priority 3: HTML5 Form requestSubmit
      if (typeof form.requestSubmit === 'function') {
        try {
          logDiag("Invoking form.requestSubmit()...");
          form.requestSubmit(sendBtn || undefined);
          return;
        } catch (e) {
          logDiag("form.requestSubmit failed: " + e.message);
        }
      }
    }

    // Priority 4: KeyboardEvent simulation
    logDiag("Dispatching Enter key event fallback...");
    textarea.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
    textarea.dispatchEvent(new KeyboardEvent('keypress', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
    textarea.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
  }

  // Execute prompt job inside Duck.ai tab
  async function executePromptJob(requestId, prompt, targetModel) {
    if (currentActiveJob) {
      throw { code: "browser_job_failed", message: "Another browser job is currently active in this tab." };
    }

    currentActiveJob = {
      requestId,
      cancelled: false,
      observer: null
    };

    logDiag(`Starting job execution for ${requestId}`);

    try {
      // 1. Check for terms / onboarding
      const onboardingBtn = queryFallback(SELECTORS.onboardingAgreeButton);
      if (onboardingBtn) {
        try {
          onboardingBtn.click();
          await new Promise(r => setTimeout(r, 400));
        } catch (e) {
          throw { code: "duck_auth_required", message: "Please accept Duck.ai terms in the open tab." };
        }
      }

      // 2. Check for usage limit banner
      const usageBanner = queryFallback(SELECTORS.usageLimitBanner);
      if (usageBanner) {
        throw { code: "duck_rate_limited", message: "Duck.ai usage limit or cooldown banner is currently active." };
      }

      // 3. Ensure target model (or default available model)
      await ensureModelSelected(targetModel);

      // 4. Locate chat input textarea
      logDiag("Locating prompt textarea...");
      let textarea = null;
      const waitTextareaStart = Date.now();
      while (Date.now() - waitTextareaStart < 10000) {
        textarea = queryFallback(SELECTORS.chatTextarea);
        if (textarea) break;
        await new Promise(r => setTimeout(r, 200));
      }

      if (!textarea) {
        throw { code: "duck_ui_changed", message: "Could not find prompt textarea in Duck.ai chat interface after 10s." };
      }

      // 5. Type serialized prompt
      logDiag(`Typing prompt (${prompt.length} chars)...`);
      await setPromptValue(textarea, prompt);
      await new Promise(r => setTimeout(r, 200));

      // 6. Submit prompt
      await submitPrompt(textarea);

      // 7. Observe streaming response
      await observeStreamingResponse(requestId);

    } catch (err) {
      const errorCode = err.code || "browser_job_failed";
      const errorMessage = err.message || String(err);
      logDiag(`Job failed with error: [${errorCode}] ${errorMessage}`);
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

  // Find the assistant response element in the DOM
  function findLatestResponseContainer() {
    // 1. Active response element with attribute data-activeresponse
    const activeEl = queryFallback(SELECTORS.activeResponse);
    if (activeEl) return activeEl;

    // 2. Element containing the copy response button
    const copyBtns = document.querySelectorAll('button[data-copyairesponse="true"]');
    if (copyBtns.length > 0) {
      const latestBtn = copyBtns[copyBtns.length - 1];
      return latestBtn.closest('[data-activeresponse]') ||
             latestBtn.closest('article') ||
             latestBtn.parentElement?.parentElement ||
             latestBtn;
    }

    // 3. Last message article or conversation turn
    const articles = document.querySelectorAll('article, [data-testid="conversation-turn"]');
    if (articles.length > 0) {
      return articles[articles.length - 1];
    }

    return null;
  }

  // Extract clean Markdown/text from assistant response container
  function extractResponseText(container) {
    if (!container) return "";
    const cloned = container.cloneNode(true);

    // Remove toolbar buttons, headers, action bars, icons, screen reader text, thinking blocks
    cloned.querySelectorAll(
      'button, [data-message-actions], header, svg, [aria-hidden="true"], .sr-only, .visually-hidden, [class*="sr-only"], [class*="visually-hidden"], details, summary, [data-testid*="thought"], [data-testid*="thinking"], [class*="thinking"], [class*="thought"], [aria-label*="think" i], [aria-label*="thought" i]'
    ).forEach(el => el.remove());

    // Format code blocks cleanly with proper markdown fences
    cloned.querySelectorAll('pre').forEach(pre => {
      const codeEl = pre.querySelector('code') || pre;
      const langMatch = (pre.className + ' ' + (codeEl.className || '')).match(/language-(\w+)/i);
      const lang = langMatch ? langMatch[1] : '';
      const codeText = (codeEl.innerText || codeEl.textContent || '').trim();
      // Remove any language toolbar badges inside the pre before extracting
      pre.querySelectorAll('button, span:first-child').forEach(el => {
        if (el !== codeEl && el.textContent.toLowerCase() === lang.toLowerCase()) {
          el.remove();
        }
      });
      const cleanCode = (codeEl.innerText || codeEl.textContent || codeText).trim();
      pre.textContent = `\n\`\`\`${lang}\n${cleanCode}\n\`\`\`\n`;
    });

    // Prefer inner markdown container if present
    const markdownBody = cloned.querySelector('[data-testid="message-content"], .markdown, [class*="markdown"], [class*="prose"]');
    const target = markdownBody || cloned;

    let text = (target.innerText || target.textContent || "").trim();

    // Strip any residual header artifacts (model names, thinking badges, durations, screen reader text)
    const headerPrefixRegex = /^(?:Duck\.ai said|GPT-6 Luna|GPT-6|Luna|Thinking)\s*:?\s*(\d+\s*[smh]\s*)?/i;
    let prevText = "";
    while (text !== prevText) {
      prevText = text;
      text = text.replace(headerPrefixRegex, "").trim();
    }

    // Ensure code blocks concatenated without whitespace are cleanly separated and fenced
    text = text.replace(/([a-z0-9_-]+)(def |class |import |from |function |const |let |var |package |#include )/g, "$1\n$2");
    text = text.replace(/^(python|javascript|js|typescript|ts|bash|sh|shell|zsh|c|cpp|go|rust|java|html|css|json|yaml|sql)\n/i, "```$1\n");
    if (text.startsWith("```") && !text.endsWith("```")) {
      text = text + "\n```";
    }

    // Deduplicate any repeated code fences like ```python\n```python
    text = text.replace(/^```([a-z0-9_-]*)\n```\1\n/i, "```$1\n");

    return text;
  }

  // Observe incremental streaming output and detect completion
  async function observeStreamingResponse(requestId) {
    logDiag("Waiting for generation to begin...");
    const startTime = Date.now();
    let responseContainer = null;
    let seenText = "";
    let lastSentLength = 0;

    // Poll up to 25s for generation to start
    while (Date.now() - startTime < 25000) {
      if (currentActiveJob?.cancelled) return;

      if (queryFallback(SELECTORS.usageLimitBanner)) {
        throw { code: "duck_rate_limited", message: "Duck.ai usage limit triggered upon prompt submission." };
      }

      // Check if stop button appeared (indicates generation in progress)
      const stopBtn = queryFallback(SELECTORS.stopButton);
      if (isElementVisible(stopBtn)) {
        logDiag("Stop button detected - model generation is in progress!");
        responseContainer = findLatestResponseContainer() || document.body;
        break;
      }

      // Check if active response element appeared
      responseContainer = findLatestResponseContainer();
      if (responseContainer) {
        const initialText = extractResponseText(responseContainer);
        if (initialText.length > 0) {
          logDiag("Active response container detected with initial content.");
          break;
        }
      }

      await new Promise(r => setTimeout(r, 200));
    }

    if (!responseContainer) {
      throw { code: "duck_ui_changed", message: "Generation did not start within 25 seconds. Ensure prompt was submitted." };
    }

    // Set up MutationObserver and completion checker
    await new Promise((resolve) => {
      let checkInterval = null;
      let idleStreak = 0;
      const generationStartTime = Date.now();

      const onTextUpdate = () => {
        if (currentActiveJob?.cancelled) {
          cleanup();
          return;
        }

        // Re-query latest container in case of DOM restructuring
        const currentContainer = findLatestResponseContainer() || responseContainer;
        const currentText = extractResponseText(currentContainer);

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

      currentActiveJob.observer.observe(document.body, {
        childList: true,
        subtree: true,
        characterData: true
      });

      // Poller to detect completion
      checkInterval = setInterval(() => {
        if (currentActiveJob?.cancelled) {
          cleanup();
          resolve();
          return;
        }

        onTextUpdate();

        const currentContainer = findLatestResponseContainer() || responseContainer;
        const currentText = extractResponseText(currentContainer);

        if (seenText.length > 0) {
          if (currentText.length === lastSentLength) {
            idleStreak++;
          } else {
            idleStreak = 0;
          }
        }

        const stopBtn = queryFallback(SELECTORS.stopButton);
        const hasVisibleStop = isElementVisible(stopBtn);
        const copyBtn = queryFallback(SELECTORS.copyButton, currentContainer);
        const hasVisibleCopy = isElementVisible(copyBtn);
        const sendBtn = queryFallback(SELECTORS.sendButton);
        const hasVisibleSend = isElementVisible(sendBtn);

        // Completion detection:
        // Generation is finished ONLY when visible Stop button is gone AND:
        // 1) A visible Copy button appeared on the active assistant response, OR
        // 2) The Send button is back and text has been stable for >= 400ms (idleStreak >= 2), OR
        // 3) Text has been completely stable with no new tokens for >= 2.0 seconds (idleStreak >= 10)
        const isDone = seenText.length > 0 && !hasVisibleStop && (
          hasVisibleCopy ||
          (hasVisibleSend && idleStreak >= 2) ||
          (idleStreak >= 10)
        );

        if (isDone) {
          logDiag(`Generation completed. Total response length: ${seenText.length} chars. (hasCopy=${hasVisibleCopy}, hasSend=${hasVisibleSend}, stop=${hasVisibleStop}, idleStreak=${idleStreak})`);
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
          return;
        }

        // Safety timeout: 120s max generation time
        if (Date.now() - generationStartTime > 120000) {
          logDiag("Generation exceeded 120s safety limit. Terminating observation.");
          cleanup();
          if (seenText.length > 0) {
            chrome.runtime.sendMessage({
              type: "JOB_COMPLETE",
              payload: {
                request_id: requestId,
                full_text: seenText,
                finish_reason: "length"
              }
            });
          } else {
            chrome.runtime.sendMessage({
              type: "JOB_ERROR",
              payload: {
                request_id: requestId,
                code: "browser_job_failed",
                message: "Generation timed out without producing text."
              }
            });
          }
          resolve();
        }
      }, 200);
    });
  }

  // Listen for messages from background service worker
  chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (message.type === "CHECK_STATUS") {
      sendResponse(inspectStatus());
      return true;
    }

    if (message.type === "ENSURE_FRESH_CHAT") {
      ensureFreshChat().then(fresh => {
        sendResponse({ fresh });
      }).catch(() => {
        sendResponse({ fresh: false });
      });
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

  // Periodic status broadcast to background
  setInterval(() => {
    try {
      const status = inspectStatus();
      chrome.runtime.sendMessage({
        type: "STATUS_UPDATE",
        payload: status
      });
    } catch (e) {}
  }, 5000);

  logDiag("Content script initialized and ready for commands.");
})();
