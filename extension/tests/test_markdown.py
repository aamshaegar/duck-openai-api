"""Runs content/markdown.js in a headless Chromium against captured Duck.ai HTML."""
import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
BROWSERS = ["chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "brave-browser",
            "/usr/lib/ungoogled-chromium/chromium"]

INLINE_CASES = {
    "nested_backticks": '<pre><code><span class="block">```js</span><span class="block">x</span><span class="block">```</span></code></pre>',
    "code_in_list": '<ol><li>Run:<pre data-language="sh"><code><span class="block">a</span><span class="block">  b</span></code></pre></li><li>Next</li></ol>',
    "bold_spacing": '<p>a<span data-streamdown="strong"> b </span>c</p>',
    "script_link": '<p><a href="javascript:alert(1)">x</a> <a href="https://e.com/a_(b)">y</a></p>',
}


def find_browser():
    for name in [os.environ.get("CHROME_BIN", "")] + BROWSERS:
        path = shutil.which(name) if name else None
        if path:
            return path
    return None


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    browser = find_browser()
    if not browser:
        pytest.skip("No Chromium-based browser found; set CHROME_BIN to run these tests")

    cases = {p.stem: p.read_text() for p in FIXTURES.glob("*.html")}
    cases.update({k: f"<div><div data-citation-scope>{v}</div></div>" for k, v in INLINE_CASES.items()})
    remaining = [["Hello wor", "Hello world"],
                 ["The answer is one house, seen", "Intro. The answer is one house; seen by staff."],
                 ["abcdefghijklmnopqrst OLD the shared tail", "NEW TEXT the shared tail and the rest"]]
    tmp = tmp_path_factory.mktemp("markdown")
    page = tmp / "page.html"
    divs = "".join(f'<div class="case" data-name="{k}">{v}</div>' for k, v in cases.items())
    page.write_text(f"""<!DOCTYPE html><meta charset="utf-8"><body>{divs}<pre id="out"></pre>
<script>{(ROOT / 'src/content/markdown.js').read_text()}</script>
<script>
const M = DuckBridgeMarkdown, out = {{}};
document.querySelectorAll('.case').forEach(c => out[c.dataset.name] = {{
  text: M.answerToMarkdown(c.firstElementChild), sources: M.sourcesToMarkdown(c.firstElementChild) }});
out.remaining = {json.dumps(remaining)}.map(([a, b]) => M.remainingText(a, b));
out.stable = [["```py\\na\\n```", "```py\\na\\n```\\n\\nx"], ["```py\\na\\nb", "```py\\na\\nb\\nc"]].map(([a, b]) => M.stablePrefix(a, b));
document.getElementById('out').textContent = JSON.stringify(out);
</script>""")
    dump = subprocess.run([browser, "--headless", "--disable-gpu", f"--user-data-dir={tmp / 'profile'}",
                           "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=50).stdout
    return json.loads(html.unescape(re.search(r'<pre id="out">(.*?)</pre>', dump, re.S).group(1)))


def test_formatted_answer(results):
    assert results["formatted-answer"]["text"] == """## Markdown sample

- First item
  - Nested item
  - Another nested item

1. First step
2. Second step

| A | B |
| --- | --- |
| 1 | 2 |

> A blockquote.

**Bold** and *italic* text, with `inline code` and a link to [Python](https://www.python.org/).

```bash
echo "Hello, world!"
```

```javascript
const greeting = "Hello";

console.log(greeting);
```"""


def test_web_search_answer_has_links_but_no_search_activity(results):
    answer = results["web-search-answer"]
    assert answer["text"] == (
        "The latest stable Python release is **Python 3.15.3**, released December 8, 2026. "
        "([python.org](https://www.python.org/doc/versions/))"
    )
    assert answer["sources"] == (
        "\n\n**Sources**\n\n- [python.org](https://www.python.org/doc/versions/)\n"
        "- [blog.python.org](https://blog.python.org/2026/12/python-3153-31411/)"
    )


def test_loading_message_is_not_an_answer(results):
    assert results["loading"] == {"text": "", "sources": ""}


def test_fence_is_longer_than_backticks_in_code(results):
    assert results["nested_backticks"]["text"] == "````\n```js\nx\n```\n````"


def test_code_inside_list_keeps_indentation(results):
    assert results["code_in_list"]["text"] == "1. Run:\n\n   ```sh\n   a\n     b\n   ```\n2. Next"


def test_inline_details(results):
    assert results["bold_spacing"]["text"] == "a **b** c"
    assert results["script_link"]["text"] == "x [y](https://e.com/a_%28b%29)"


def test_temporary_closing_fence_is_not_streamed(results):
    assert results["stable"] == ["```py\na", "```py\na\nb"]


def test_changed_text_is_never_repeated(results):
    assert results["remaining"][0] == "ld"
    assert "Intro. The answer" not in results["remaining"][1]
    assert results["remaining"][2] == " and the rest"
