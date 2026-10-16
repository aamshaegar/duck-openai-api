/**
 * Centralized DOM Selectors for Duck.ai
 *
 * Keep all website-specific selectors in this file so that changes to Duck.ai's
 * layout or class names can be adapted in a single place without modifying logic.
 */

export const SELECTORS = {
  // Model Picker Trigger
  modelPickerButton: [
    'button[data-testid="model-picker-button"]',
    'button[aria-label*="model" i]',
    'button[aria-label*="Change default model" i]'
  ],

  // Model Options in Dropdown
  modelOptionLuna: [
    '[data-testid="model-picker-row-gpt-6-luna"]',
    '[role="menuitemradio"][data-testid*="gpt-6-luna"]',
    '[role="menuitemradio"]:has(span:contains("GPT-6"))',
    '[role="menuitemradio"]'
  ],

  // Prompt Textarea Input
  chatTextarea: [
    'textarea[name="user-prompt"]',
    '[data-testid="duckai-chat-input"] textarea',
    'textarea[placeholder*="Ask" i]',
    'textarea[aria-label*="Ask" i]',
    'textarea'
  ],

  // Send / Submit Button
  sendButton: [
    'button[aria-label="Send"]',
    'button[aria-label="Ask"]',
    '[data-testid="duckai-chat-input"] button[variant="primary"]',
    '[data-testid="duckai-chat-input"] button[type="submit"]'
  ],

  // Stop Generation Button
  stopButton: [
    'button[aria-label="Stop generating"]',
    '[data-testid="duckai-chat-input"] button[aria-label*="Stop" i]'
  ],

  // Active / Ongoing Assistant Response
  activeResponse: [
    '[data-activeresponse="true"]',
    '[data-activeresponse]'
  ],

  // Any Assistant Response Container
  assistantResponse: [
    '[data-activeresponse="true"]',
    '[data-activeresponse]',
    '[data-testid*="assistant"]'
  ],

  // Onboarding / Terms Agreement Button
  onboardingAgreeButton: [
    '[data-testid="DUCKAI_ONBOARDING_AGREE"]',
    'button:has-text("I Agree")',
    'button:has-text("Get Started")'
  ],

  // Usage Limit / Cooldown Banner
  usageLimitBanner: [
    '[data-testid="UsageLimitBanner"]',
    '[data-testid="UsageLimitModelSwitchNotification"]',
    '[data-testid="image-generation-limit-message"]'
  ],

  // New Chat Trigger
  newChatButton: [
    'button[aria-label="New Chat"]',
    'button[aria-label="New chat"]',
    'button[aria-label="New Chat (⌘O)"]'
  ]
};

/**
 * Helper to query the first matching element from a prioritized list of selectors.
 * Supports simple text matching via :has-text("...") and :contains("...") fallbacks.
 */
export function querySelectorFallback(selectors, root = document) {
  if (!Array.isArray(selectors)) {
    selectors = [selectors];
  }

  for (const selector of selectors) {
    try {
      // Handle custom pseudo-selectors safely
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
    } catch (e) {
      // Ignore invalid selector syntax in fallbacks
    }
  }
  return null;
}
