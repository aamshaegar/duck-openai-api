# Duck.ai Bridge for Continue

Use the chat models from [Duck.ai](https://duck.ai), such as GPT-6 Luna and Claude Haiku, inside your code editor, through the [Continue](https://github.com/continuedev/continue) extension.

The bridge runs on your computer and offers a standard OpenAI-compatible API, so other clients that speak it work too, such as [9Router](docs/9router-setup.md).

```
Continue (VS Code / VSCodium)
   │  HTTP, port 8787
   ▼
Bridge backend (Python)
   │  WebSocket
   ▼
Browser extension  ──►  Duck.ai tab
```

## Contents

1. [Two modes: chat and agent](#1-two-modes-chat-and-agent)
2. [Install](#2-install)
3. [Start the bridge](#3-start-the-bridge)
4. [Set up Continue](#4-set-up-continue)
5. [Use Chat mode](#5-use-chat-mode)
6. [Use Agent mode](#6-use-agent-mode)
7. [Settings](#7-settings)
8. [Troubleshooting](#8-troubleshooting)
9. [Limits, safety and privacy](#9-limits-safety-and-privacy)
10. [API examples](#10-api-examples)
11. [Development](#11-development)

## 1. Two modes: chat and agent

| | Chat | Agent |
|---|---|---|
| **Start with** | `make run` | `make agent` |
| **What it does** | Answers questions and writes code for you to apply | Finds, reads, creates and edits files, and runs commands |
| **What it sees** | Only what you attach with `@` | Any project file it asks to read |
| **Mode to pick in Continue** | Chat | Agent, or Plan for read-only |
| **Duck.ai requests used** | One per message | One per step. Several actions can share a step |

`make agent` also handles Chat, so you can leave it running for both.

## 2. Install

You need:

- Linux or macOS (on Windows, use WSL for the backend)
- Python 3.11 or newer, Git and `make`
- Chrome, Chromium, Brave or Edge
- VS Code or VSCodium

### Download and configure

```bash
git clone -b continue-integration https://github.com/aamshaegar/duck-openai-api.git
cd duck-openai-api
cp backend/.env.example .env
```

Create two random values by running this twice:

```bash
python3 -c "import secrets; print(secrets.token_hex(24))"
```

Put them in `.env`:

```ini
DUCK_BRIDGE_API_KEY=first-value
EXTENSION_AUTH_SECRET=second-value
```

Continue uses the first. The browser extension uses the second. Keep both private. If you leave the example values, the bridge makes up new ones at every start and you have to re-enter them each time.

### Add the browser extension

1. Open `chrome://extensions` and turn on **Developer mode**.
2. Click **Load unpacked** and select this project's `extension` folder.
3. Click the extension's icon, then **Settings**.
4. Enter your `EXTENSION_AUTH_SECRET` and click **Save Settings**.

Load only one version of this extension. Two at once keep disconnecting each other.

## 3. Start the bridge

1. In the project folder, run one of these and leave the terminal open. The first start also installs what it needs.

   ```bash
   make run      # chat only
   make agent    # chat and agent
   ```

2. Open <https://duck.ai>, and accept the terms if asked. Leave the tab open. The bridge selects the model for you.
3. Check the connection from another terminal:

   ```bash
   curl http://127.0.0.1:8787/healthz
   ```

   You want to see `"current_state":"ready"`.

To stop the bridge, press `Ctrl+C` in its terminal.

## 4. Set up Continue

1. In your editor, press `Ctrl+Shift+X`, search for **Continue** and install it.
2. Open `~/.continue/config.yaml` and use this, with your own key:

   ```yaml
   name: Local Config
   version: 1.0.0
   schema: v1
   models:
     - name: Duck.ai GPT-6 Luna
       provider: openai
       model: gpt-6-luna
       useResponsesApi: false
       apiBase: http://127.0.0.1:8787/v1
       apiKey: YOUR_DUCK_BRIDGE_API_KEY
       roles: [chat, edit]
       defaultCompletionOptions:
         contextLength: 8000
         maxTokens: 2000
   context:
     - provider: file
     - provider: currentFile
     - provider: code
     - provider: diff
     - provider: terminal
     - provider: problems
   ```

   `useResponsesApi: false` is required. Without it, Continue shows `{"detail":"Not Found"}`.

   To choose between models in Continue, repeat the `- name:` block with another `name` and a `model` from [Models and expected cost](#models-and-expected-cost). Add `:reasoning` to a model for a [Reasoning mode](#modes) entry.

3. Press `Ctrl+Shift+P` and run **Developer: Reload Window**.
4. In Continue's settings, turn off **Enable Session Titles**. It sends an extra Duck.ai request to name each chat.

**Chat on the right, code on the left:** right-click the Continue icon and choose **Move To → Secondary Side Bar**. `Ctrl+Alt+B` shows or hides it.

To use a local model from LM Studio as well, see the [user guide](docs/user-guide.pdf).

## 5. Use Chat mode

Select **Chat** under Continue's message box.

- **Ask about a file:** type `@`, choose the file and write your question.
- **Use the answer:** open the file to change, click **Apply** above the code block, and review the changes.
- **Edit selected code:** select it, press `Ctrl+I` and describe the change.

| Shortcut | Action |
|---|---|
| `Ctrl+L` | Open chat, with any selected code attached |
| `Ctrl+I` | Edit the selected code |
| `Ctrl+Shift+Enter` | Accept all changes |
| `Ctrl+Shift+Backspace` | Reject all changes |

## 6. Use Agent mode

> **Experimental.** It has completed small tasks in testing: finding and fixing a bug, then writing and running a test. It has not been tested on large projects, and Duck.ai's speed varies: a step can take from 3 to 25 seconds or more.

1. Save your work in Git, so you can undo anything:

   ```bash
   git add -A && git commit -m "Before using the agent"
   ```

2. Start the bridge with `make agent`. Its startup text shows `Agent Mode : True`.
3. In your editor, open your project with **File → Open Folder**.
4. In Continue, switch from **Chat** to **Agent**.
5. Describe one clear task, and say how to check it:

   > The total in `cart.py` is wrong. Fix it, add a small test in `test_cart.py`, and run it.

6. Continue asks before it edits a file or runs a command. Read each request, then accept or reject it.
7. Review the result with `git diff`.

**Plan** mode works the same way but can only read, which is useful for exploring a project first.

### Get better results

- Give one small task at a time, and name every file involved, so the model can read them all in one request.
- Start a new chat for each task. Long chats run into the size limit.
- If it says it can't access your files, send the message again or name the file.
- In Continue's **Tools** settings, exclude tools you don't need. Their descriptions use up space in every request.

### Stay safe

- Keep file editing and terminal commands on **Ask First** in Continue's **Tools** settings. Don't set them to **Automatic**.
- Text inside files and web pages can try to give the agent instructions. Be careful with projects you don't trust.
- Never let it work with passwords, keys or production systems. Everything it reads is sent to Duck.ai.

### How it works

Duck.ai has no tool support, so the bridge adds it:

1. Continue sends its list of tools. The bridge describes them to the model in the prompt.
2. The model replies with a request, such as "read `cart.py`".
3. The bridge checks it and passes it to Continue as a normal OpenAI tool call. Incomplete requests and unknown tools are shown as text and never run.
4. Continue asks you if needed, runs the tool and sends back the result. This repeats until the task is done.

To use fewer Duck.ai requests, the bridge asks the model to combine actions that don't depend on each other, such as reading several files. An edit and the test that checks it stay in separate steps, because Continue may run combined actions at the same time. The bridge's terminal shows how many actions each reply asked for, and `GET /v1/usage` shows the requests used today.

The bridge never touches your files or runs commands itself. It depends on the model following a text format, so it is less reliable than a model with built-in tool support.

## 7. Settings

Set these in `.env`, then restart the bridge.

| Setting | Default | Meaning |
|---|---|---|
| `DUCK_BRIDGE_API_KEY` | random | Key that clients such as Continue must send |
| `EXTENSION_AUTH_SECRET` | random | Secret the browser extension must send |
| `AGENT_MODE` | `false` | Accept tools. `make agent` turns this on for one run |
| `DUCK_BRIDGE_HOST` | `127.0.0.1` | Address to listen on. Leave as is, so only your computer can connect |
| `DUCK_BRIDGE_PORT` | `8787` | Port. If you change it, also update Continue and the extension |
| `MAX_PROMPT_CHARS` | `32000` | Longest request accepted |
| `REQUEST_TIMEOUT_SECONDS` | `180` | How long to wait for an answer |
| `MIN_REQUEST_INTERVAL_SECONDS` | `2.0` | Shortest time between two requests |
| `EXTENSION_RECONNECT_WAIT_SECONDS` | `10` | How long a request waits for the extension to reconnect |
| `QUEUE_MAX_SIZE` | `50` | Most requests that can wait in line |
| `STRICT_COMPATIBILITY_MODE` | `true` | Reject settings Duck.ai can't apply, such as temperature. Use `false` if a client always sends them |

### Models and expected cost

| `model` | Expected cost | Duck.ai plan |
|---|---|---|
| `gpt-6-luna` | Extra low | Free |
| `mistral-small-4` | Extra low | Free |
| `gpt-oss-120b` | Extra low | Free |
| `gemma-4-31b` | Extra low | Free |
| `gpt-5.4-mini` | Low | Free |
| `claude-haiku-5-5` | Medium | Free |
| `gpt-6.1-terra` | High | Plus |
| `claude-sonnet-5-5` | High | Plus |
| `claude-opus-5-5` | Extra high | Pro |
| `gpt-6.2-sol` | Extra high | Pro |
| `duck-selected` | That of the model used | Any |

`duck-selected` uses whichever model is selected in the Duck.ai tab. For the others, the bridge selects the model in the tab, and returns an error if it isn't available rather than using a different one.

### Modes

The bridge always uses **Fast** mode unless a request asks for more, even if the Duck.ai tab was left on another mode. To choose a mode, add it to the model name:

| Example | Mode | Expected cost |
|---|---|---|
| `gpt-6-luna` | Fast | As in the table above |
| `gpt-6-luna:reasoning` | Reasoning | Reaches the limit 2-5x sooner, according to Duck.ai |
| `gpt-5.4-mini:extended` | Extended reasoning | 2-5x or more. Needs Duck.ai Pro |

- `:reasoning` works with Luna, Gemma, GPT-5.4 mini, Haiku, Terra, Sonnet, Opus, Sol and `duck-selected`. Mistral and gpt-oss have no modes.
- `:extended` works with GPT-5.4 mini, Terra, Opus and Sol.
- Clients can send OpenAI's `reasoning_effort` instead: `none` or `minimal` is Fast, `low` or `medium` is Reasoning, and `high` is Extended.

### Use less of your limit

- Stay in Fast mode, and save Reasoning for complex problems.
- Start a new chat when you change topic. Continue sends the whole conversation with every message, so long chats cost more. The bridge's terminal reminds you when a chat gets long.

### Tokens and cost of each request

Run this while the bridge is running to see today's requests, with the tokens sent and received and the expected cost of each:

```bash
make usage
```

The cost is how fast a model uses up your Duck.ai allowance, [as published by DuckDuckGo](https://duckduckgo.com/duckduckgo-help-pages/choosing-the-best-model-for-my-duckai-chat). It is a level, not a price, and long conversations cost more. Cost and tokens also appear in:

- the bridge's terminal, after each answer
- `usage` in each API response. When streaming, set `"stream_options": {"include_usage": true}`, as Continue does
- `GET /v1/usage`, with totals by model and cost level, and the last 100 requests under `recent`. Each has the same `id` as its API response. It starts again at midnight UTC and when the bridge restarts

Continue has its own counter in its settings, under **Token usage**, by day and by model. It counts tokens itself, so its numbers differ from the bridge's, which also include the instructions the bridge adds. Both are estimates: Duck.ai doesn't report real token counts.

Duck.ai doesn't publish its daily limit, so the bridge can't tell how much is left.

## 8. Troubleshooting

| What you see | What to do |
|---|---|
| `{"detail":"Not Found"}` | Add `useResponsesApi: false` to the model in Continue's config and reload the window |
| Connection refused | Start the bridge |
| 401, invalid API key | Make `apiKey` in Continue match `DUCK_BRIDGE_API_KEY` in `.env` |
| 503, extension is disconnected | Click **Reconnect** in the extension. If that fails, check that its secret matches `.env` |
| 503, no active Duck.ai tab | Open <https://duck.ai> and leave it open |
| 400, tools not supported | Restart with `make agent`, or switch Continue to **Chat** |
| 400, exceeds maximum allowed limit | Start a new chat, or attach fewer files |
| 400, Duck.ai does not offer this model | Choose one of the models listed in the error, or check your Duck.ai plan |
| 400, no such mode | The model or your Duck.ai plan lacks that mode. Remove `:reasoning` or `:extended` from the model name |
| 429, usage limit | Wait for Duck.ai's daily reset, or use another model |
| A `tool_call` block appears as text | The model wrote an invalid request. Send the message again |
| Links, lists or code look wrong | Reload the extension in `chrome://extensions` and refresh the Duck.ai tab. Old messages keep their old formatting |
| It stopped working after Duck.ai changed its site | Update `extension/src/shared/selectors.js` and `extension/src/content/markdown.js` |

More detail: [docs/troubleshooting.md](docs/troubleshooting.md).

### Update to a new version

1. Stop the bridge and run `git pull`.
2. Start it again.
3. Click the reload icon on the extension in `chrome://extensions`, then refresh the Duck.ai tab.

## 9. Limits, safety and privacy

- Duck.ai's free tier has a daily limit. Agent mode reaches it sooner.
- Requests run one at a time, in a visible browser tab. Don't type in that tab while it works.
- Images and other attachments are not supported.
- In long agent chats, the oldest tool results are shortened to fit.
- Token counts are estimates.
- Your messages, attached files and everything the agent reads are sent to Duck.ai.
- The bridge only accepts connections from your own computer, and needs a key. See [docs/security.md](docs/security.md).
- Its terminal shows both keys at startup. Remove those lines before you share its output.

## 10. API examples

```bash
export KEY=YOUR_DUCK_BRIDGE_API_KEY

# Today's requests and expected cost
curl http://127.0.0.1:8787/v1/usage -H "Authorization: Bearer $KEY"

# List models
curl http://127.0.0.1:8787/v1/models -H "Authorization: Bearer $KEY"

# Ask a question. Add "stream": true to receive the answer as it is written
curl http://127.0.0.1:8787/v1/chat/completions \
  -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"model": "gpt-6-luna", "messages": [{"role": "user", "content": "Explain list comprehensions."}]}'
```

With agent mode on, the same endpoint accepts `tools` and `tool_choice` and returns `tool_calls`, as in OpenAI's API.

## 11. Development

```bash
make test
```

Run `make run` once first, to create the Python environment. The formatting tests need a Chromium-based browser; if none is found they are skipped, or set `CHROME_BIN` to its path.

| Path | Purpose |
|---|---|
| `backend/app/openai_api.py` | API endpoints |
| `backend/app/agent_tools.py` | Agent mode: tool instructions and parsing |
| `scripts/usage.py` | Prints today's usage for `make usage` |
| `backend/app/model_catalog.py` | Models, their expected cost and today's usage |
| `backend/app/transcript.py` | Turns a conversation into one prompt |
| `backend/app/queue_manager.py` | Runs one request at a time |
| `backend/app/extension_channel.py` | Connection to the browser extension |
| `extension/src/content/markdown.js` | Converts Duck.ai's page to Markdown |
| `extension/src/content/duckai-automation.js` | Types prompts and streams answers |
| `extension/src/content/model-picker.js` | Selects the model and confirms it |
| `extension/src/shared/selectors.js` | Page elements to update if Duck.ai changes |

See [docs/architecture.md](docs/architecture.md) for the design.

## Credits and license

Based on [emahboubinia/duckai-openai-api](https://github.com/emahboubinia/duckai-openai-api). The original project does not state a license, so ask its author before redistributing this code.
