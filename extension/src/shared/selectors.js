/**
 * Centralized DOM Selectors for Duck.ai
 *
 * Keep all website-specific selectors in this file so that changes to Duck.ai's
 * layout can be adapted in a single place. Loaded before duckai-automation.js.
 * The structure of the answer itself is handled in content/markdown.js.
 */

globalThis.DuckBridgeSelectors = (() => {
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

  return { SELECTORS, queryFallback };
})();
