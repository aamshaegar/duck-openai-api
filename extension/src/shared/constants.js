/**
 * Shared constants and configuration for the Chrome Extension
 */

export const DEFAULT_CONFIG = {
  backendWsUrl: 'ws://127.0.0.1:8787/ws/extension',
  authSecret: 'ext-secret-local-dev',
  targetModel: 'gpt-6-luna',
  reconnectIntervalMs: 3000,
  maxReconnectIntervalMs: 30000,
  duckAiOrigin: 'https://duck.ai'
};

export const MESSAGE_TYPES = {
  // Backend -> Extension
  START_JOB: 'START_JOB',
  CANCEL_JOB: 'CANCEL_JOB',
  PING: 'PING',

  // Extension -> Backend
  STATUS_UPDATE: 'STATUS_UPDATE',
  JOB_CHUNK: 'JOB_CHUNK',
  JOB_COMPLETE: 'JOB_COMPLETE',
  JOB_ERROR: 'JOB_ERROR',
  PONG: 'PONG'
};

export const ERROR_CODES = {
  RATE_LIMITED: 'duck_rate_limited',
  AUTH_REQUIRED: 'duck_auth_required',
  UI_CHANGED: 'duck_ui_changed',
  JOB_FAILED: 'browser_job_failed'
};

export const STORAGE_KEYS = {
  BACKEND_WS_URL: 'duck_bridge_ws_url',
  AUTH_SECRET: 'duck_bridge_auth_secret',
  LAST_STATUS: 'duck_bridge_last_status'
};
