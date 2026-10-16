/**
 * Popup UI Controller
 */

function updateUI(state) {
  const backendBadge = document.getElementById('backend-badge');
  const tabStatus = document.getElementById('tab-status');
  const modelStatus = document.getElementById('model-status');
  const jobStatus = document.getElementById('job-status');
  const errorBox = document.getElementById('error-box');
  const errorMessage = document.getElementById('error-message');

  // Backend connection badge
  if (state.backendConnected) {
    backendBadge.textContent = 'Connected';
    backendBadge.className = 'badge badge-connected';
  } else {
    backendBadge.textContent = 'Disconnected';
    backendBadge.className = 'badge badge-disconnected';
  }

  // Duck.ai Tab status
  if (state.tabFound) {
    if (state.authRequired) {
      tabStatus.textContent = 'Terms / Auth Needed';
      tabStatus.className = 'val val-warning';
    } else if (state.rateLimited) {
      tabStatus.textContent = 'Rate Limited';
      tabStatus.className = 'val val-error';
    } else {
      tabStatus.textContent = 'Ready';
      tabStatus.className = 'val val-success';
    }
  } else {
    tabStatus.textContent = 'Tab Missing';
    tabStatus.className = 'val val-warning';
  }

  // Detected model
  if (state.detectedModel) {
    modelStatus.textContent = state.detectedModel;
    modelStatus.className = 'val val-info';
  } else {
    modelStatus.textContent = 'Not Verified';
    modelStatus.className = 'val val-warning';
  }

  // Active Job status
  if (state.currentJobId) {
    jobStatus.textContent = `Processing (${state.currentJobId.slice(0, 12)}...)`;
    jobStatus.className = 'val val-info';
  } else {
    jobStatus.textContent = 'Idle';
    jobStatus.className = 'val';
  }

  // Error Message Box
  if (state.lastError) {
    errorMessage.textContent = state.lastError;
    errorBox.classList.remove('hidden');
  } else {
    errorBox.classList.add('hidden');
  }
}

async function refreshState() {
  try {
    chrome.runtime.sendMessage({ type: 'GET_STATE' }, (response) => {
      if (response) {
        window.lastStateSnapshot = response;
        updateUI(response);
      }
    });
  } catch (err) {
    console.error("Failed to query extension state:", err);
  }
}

document.addEventListener('DOMContentLoaded', () => {
  refreshState();
  setInterval(refreshState, 1500);

  // Reconnect button
  document.getElementById('btn-reconnect').addEventListener('click', () => {
    chrome.runtime.sendMessage({ type: 'RECONNECT' }, () => {
      refreshState();
    });
  });

  // Open Duck.ai button
  document.getElementById('btn-open-duck').addEventListener('click', () => {
    chrome.runtime.sendMessage({ type: 'OPEN_DUCK_AI' }, () => {
      window.close();
    });
  });

  // Diagnostics button
  document.getElementById('btn-diagnostics').addEventListener('click', () => {
    const modal = document.getElementById('diagnostics-modal');
    const pre = document.getElementById('diagnostics-json');
    pre.textContent = JSON.stringify(window.lastStateSnapshot || { status: "unknown" }, null, 2);
    modal.classList.remove('hidden');
  });

  document.getElementById('btn-close-diag').addEventListener('click', () => {
    document.getElementById('diagnostics-modal').classList.add('hidden');
  });

  // Settings / Options link
  document.getElementById('btn-options').addEventListener('click', () => {
    if (chrome.runtime.openOptionsPage) {
      chrome.runtime.openOptionsPage();
    } else {
      window.open(chrome.runtime.getURL('src/options/options.html'));
    }
  });
});
