/**
 * Extension Options Controller
 */

document.addEventListener('DOMContentLoaded', async () => {
  const urlInput = document.getElementById('backend-url');
  const secretInput = document.getElementById('auth-secret');
  const saveBtn = document.getElementById('btn-save');
  const saveStatus = document.getElementById('save-status');

  // Load current values
  const stored = await chrome.storage.local.get(['duck_bridge_ws_url', 'duck_bridge_auth_secret']);
  urlInput.value = stored.duck_bridge_ws_url || 'ws://127.0.0.1:8787/ws/extension';
  secretInput.value = stored.duck_bridge_auth_secret || '';

  // Save on button click
  saveBtn.addEventListener('click', async () => {
    const wsUrl = urlInput.value.trim() || 'ws://127.0.0.1:8787/ws/extension';
    const secret = secretInput.value.trim();

    await chrome.storage.local.set({
      duck_bridge_ws_url: wsUrl,
      duck_bridge_auth_secret: secret
    });

    saveStatus.textContent = 'Saved! Reconnecting...';
    setTimeout(() => { saveStatus.textContent = ''; }, 3000);

    // Ask background worker to reconnect immediately with updated settings
    chrome.runtime.sendMessage({ type: 'RECONNECT' });
  });
});
