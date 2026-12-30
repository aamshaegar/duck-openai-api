# 9Router Custom Provider Setup Guide

This guide describes how to register the local Duck.ai Bridge as an OpenAI-compatible custom provider in **9Router (v0.5.x+)**.

---

## 1. Quick Verification Before Setup

Before adding the provider to 9Router, ensure the bridge backend and Chrome extension are running and ready.

### Test Model Discovery:
```bash
curl -s http://127.0.0.1:8787/v1/models \
  -H "Authorization: Bearer YOUR_DUCK_BRIDGE_API_KEY"
```

Expected response (shortened; the full list has every model and mode):
```json
{
  "object": "list",
  "data": [
    {
      "id": "gpt-6-luna",
      "object": "model",
      "owned_by": "duck.ai",
      "expected_cost": "extra low",
      "mode": "fast"
    },
    {
      "id": "gpt-6-luna:reasoning",
      "object": "model",
      "owned_by": "duck.ai",
      "expected_cost": "extra low, 2-5x for reasoning",
      "mode": "reasoning"
    }
  ]
}
```

### Test Non-Streaming Chat Completion:
```bash
curl -s http://127.0.0.1:8787/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_DUCK_BRIDGE_API_KEY" \
  -d '{
    "model": "gpt-6-luna",
    "messages": [
      {"role": "system", "content": "You are a concise assistant."},
      {"role": "user", "content": "What is 2 + 2?"}
    ],
    "stream": false
  }'
```

### Test Streaming Chat Completion:
```bash
curl -N http://127.0.0.1:8787/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_DUCK_BRIDGE_API_KEY" \
  -d '{
    "model": "gpt-6-luna",
    "messages": [
      {"role": "user", "content": "Count from 1 to 5."}
    ],
    "stream": true
  }'
```

---

## 2. Registering in 9Router Web Dashboard

9Router runs its administrative dashboard by default at `http://127.0.0.1:20128/dashboard`.

### Step 1: Open 9Router Dashboard
1. Ensure 9Router is active (`9router` or `lsof -i :20128`).
2. Navigate to: `http://127.0.0.1:20128/dashboard`

### Step 2: Add Provider Node
1. In the sidebar or top navigation, click on **Providers** (or **Provider Nodes**).
2. Click **+ Add Provider** and choose **OpenAI Compatible**.
3. Fill in the provider settings:
   - **Provider Name**: `Duck.ai`
   - **Base URL**: `http://127.0.0.1:8787/v1`
   - **API Type**: `chat`
   - **Prefix**: `sk-duck` (or default)
4. Click **Save** or **Create Provider**.

### Step 3: Add Connection / Account Credentials
1. Click into the newly created `Duck.ai` provider node.
2. Under **Connections / Accounts**, click **Add Connection**.
3. Enter:
   - **Account Name**: `Local Bridge Account`
   - **API Key**: Enter the value of your configured `DUCK_BRIDGE_API_KEY` (e.g. from `.env` or terminal startup banner).
4. Save and ensure the connection toggle is **Active**.

### Step 4: Add Supported Models
1. In the Models section of the custom provider, add:
   - **Model ID**: `gpt-6-luna`
   - **Display Name**: `GPT-6 Luna (Duck.ai)`
2. Repeat for any other model, such as `claude-haiku-5-5`, or `gpt-6-luna:reasoning` for Reasoning mode. The README lists them all under "Models and expected cost".

---

## 3. Using with Client Tools via 9Router

Once configured in 9Router, any AI client connected to 9Router can use the models you added:

### OpenAI SDK / Generic Client:
- **Base URL**: `http://127.0.0.1:20128/v1`
- **Model**: `gpt-6-luna`
- **API Key**: Any 9Router API key configured in your 9Router dashboard.

### Claude Code CLI:
```bash
9router show claude
```
Configure your Claude Code or other CLI tool to use `http://127.0.0.1:20128` as its proxy gateway.

---

## 4. Important Compatibility Constraints for Clients & Agents

> [!WARNING]
> **Tool calling is emulated**:
> Duck.ai has no native tool support. By default, requests with `tools` are rejected with HTTP 400 (`unsupported_feature`).
> Start the bridge with `make agent` to accept them. The model then asks for tools in a text format that the bridge converts, which is less reliable than native support. See "Use Agent mode" in the README.

> [!NOTE]
> **Text Only**:
> Image, audio, and multimodal message parts are rejected. All inputs must be standard strings.
