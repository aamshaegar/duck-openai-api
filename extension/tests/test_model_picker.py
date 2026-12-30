"""Runs content/model-picker.js in a headless Chromium against a copy of Duck.ai's picker markup."""
import html
import json
import re
import subprocess

import pytest

from test_markdown import ROOT, find_browser

PAGE = """<!DOCTYPE html><meta charset="utf-8"><body><div id="app"></div><pre id="out"></pre>
<script>%s</script><script>%s</script>
<script>
// Rows exist only while the menu is open, and choosing one closes it, as on Duck.ai
const MODELS = ['gpt-6-luna', 'gpt-5.4-mini', 'tinfoil/gpt-oss-120b', 'claude-haiku-5-5'];
let selected, open, stuck, mode, modeOpen, modes = ['reasoning', 'fast'];
function render() {
  const row = (id, locked) => `<button role="menuitemradio" data-testid="model-picker-row-${id}"
    aria-checked="${id === selected}" ${locked ? 'aria-disabled="true"' : ''}>${id}</button>`;
  app.innerHTML = '<button data-testid="model-picker-button">GPT-6</button>' +
    (selected === 'gpt-6-luna' ? '<button data-testid="duckai-reasoning-button">Veloce</button>' : '') +
    (modeOpen ? '<div role="menu">' + modes.map(m => `<button role="menuitemradio" data-mode="${m}"
      aria-checked="${m === mode}">translated</button>`).join('') + '</div>' : '') +
    (open ? MODELS.map(m => row(m)).join('') + row('gpt-6.1-terra', true) : '');
}
app.addEventListener('click', e => {
  const id = e.target.dataset.testid;
  if (id === 'model-picker-button') open = !open;
  else if (id === 'duckai-reasoning-button') modeOpen = !modeOpen;
  else if (e.target.dataset.mode) { if (!stuck) mode = e.target.dataset.mode; modeOpen = false; }
  else if (!e.target.hasAttribute('aria-disabled')) { if (!stuck) selected = id.slice(17); open = false; }
  setTimeout(render, 20);
});
async function run(target, { start = 'gpt-6-luna', broken = false, noPicker = false } = {}) {
  selected = start; open = false; stuck = broken; render();
  if (noPicker) app.innerHTML = '';
  const result = {};
  try { result.used = await DuckBridgeModelPicker.selectModel(target, 100); } catch (e) { result.error = e; }
  await new Promise(r => setTimeout(r, 40));
  return { ...result, selected, open };
}
async function runMode(target, { start = 'fast', model = 'gpt-6-luna', broken = false } = {}) {
  selected = model; open = modeOpen = false; mode = start; stuck = broken; render();
  const result = {};
  try { result.used = await DuckBridgeModelPicker.selectMode(target); } catch (e) { result.error = e.code; }
  await new Promise(r => setTimeout(r, 40));
  return { ...result, mode, open: modeOpen };
}
(async () => {
  const mode = {
    default: await runMode(undefined, { start: 'reasoning' }), reasoning: await runMode('reasoning'),
    same: await runMode('fast'), extended: await runMode('extended'), stuck: await runMode('reasoning', { broken: true }),
    noModesFast: await runMode('fast', { model: 'gpt-5.4-mini' }),
    noModesReasoning: await runMode('reasoning', { model: 'gpt-5.4-mini' }) };
  const [switched, same, slash, current, locked, missing, stuckRun, noPicker] = [
    await run('claude-haiku-5-5'), await run('gpt-6-luna'), await run('tinfoil/gpt-oss-120b'),
    await run('duck-selected', { start: 'gpt-5.4-mini' }), await run('gpt-6.1-terra'),
    await run('gpt-9'), await run('gpt-5.4-mini', { broken: true }), await run('gpt-6-luna', { noPicker: true })];
  out.textContent = JSON.stringify({ switched, same, slash, current, locked, missing, stuck: stuckRun, noPicker, mode });
})();
</script>"""


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    browser = find_browser()
    if not browser:
        pytest.skip("No Chromium-based browser found; set CHROME_BIN to run these tests")
    tmp = tmp_path_factory.mktemp("picker")
    page = tmp / "page.html"
    page.write_text(PAGE % ((ROOT / "src/shared/selectors.js").read_text(),
                            (ROOT / "src/content/model-picker.js").read_text()))
    dump = subprocess.run([browser, "--headless", "--disable-gpu", f"--user-data-dir={tmp / 'profile'}",
                           "--virtual-time-budget=30000", "--dump-dom", page.as_uri()],
                          capture_output=True, text=True, timeout=50).stdout
    return json.loads(html.unescape(re.search(r'<pre id="out">(.*?)</pre>', dump, re.S).group(1)))


@pytest.mark.parametrize("case, model", [
    ("switched", "claude-haiku-5-5"), ("same", "gpt-6-luna"), ("slash", "tinfoil/gpt-oss-120b")])
def test_requested_model_is_selected_and_menu_closed(results, case, model):
    assert results[case] == {"used": model, "selected": model, "open": False}


def test_current_model_is_kept_and_reported(results):
    assert results["current"] == {"used": "gpt-5.4-mini", "selected": "gpt-5.4-mini", "open": False}


@pytest.mark.parametrize("case", ["locked", "missing"])
def test_unavailable_model_is_an_error_not_another_model(results, case):
    result = results[case]
    assert result["error"]["code"] == "duck_model_unavailable"
    assert "claude-haiku-5-5" in result["error"]["message"]
    assert result["selected"] == "gpt-6-luna" and not result["open"]


@pytest.mark.parametrize("case", ["stuck", "noPicker"])
def test_unconfirmed_selection_is_an_error(results, case):
    assert results[case]["error"]["code"] == "duck_ui_changed"


@pytest.mark.parametrize("case, expected", [
    ("default", {"used": "fast", "mode": "fast"}),
    ("reasoning", {"used": "reasoning", "mode": "reasoning"}),
    ("same", {"used": "fast", "mode": "fast"}),
    ("extended", {"error": "duck_mode_unavailable", "mode": "fast"}),
    ("stuck", {"error": "duck_ui_changed", "mode": "fast"}),
    ("noModesFast", {"used": None, "mode": "fast"}),
    ("noModesReasoning", {"error": "duck_mode_unavailable", "mode": "fast"}),
])
def test_mode(results, case, expected):
    assert results["mode"][case] == {**expected, "open": False}
