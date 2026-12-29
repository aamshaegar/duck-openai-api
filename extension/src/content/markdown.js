/**
 * Duck.ai answer -> Markdown
 *
 * Turns the HTML that Duck.ai renders for an answer back into Markdown, so API
 * clients can show headings, links and code properly. Loaded before
 * duckai-automation.js, and free of extension APIs so it can be tested alone.
 */

globalThis.DuckBridgeMarkdown = (() => {
  // The answer itself. Search activity, reasoning and the model name live outside it.
  const ANSWER_SELECTOR = '[data-citation-scope]';
  const CITATION_SELECTOR = 'button[aria-label*="citation" i]';

  // Used only if Duck.ai drops ANSWER_SELECTOR and the whole message has to be read
  const FALLBACK_SKIP_SELECTOR =
    '[inert], [data-response-heading], [id^="heading-"], [data-message-actions], header, details, [class*="sr-only"]';
  const SKIP_SELECTOR = 'button, svg, img, style, script, [aria-hidden="true"], [data-streamdown="code-block-header"], [data-streamdown="code-block-actions"]';

  const BLOCK_TAGS = new Set(['P', 'DIV', 'SECTION', 'ARTICLE', 'UL', 'OL', 'TABLE']);

  function hostOf(url) {
    try {
      return new URL(url).hostname.replace(/^www\./, '');
    } catch (e) {
      return '';
    }
  }

  function isWebLink(url) {
    return /^https?:\/\//i.test(url || '');
  }

  function linkTo(label, url) {
    const safeUrl = url.replace(/\(/g, '%28').replace(/\)/g, '%29').replace(/\s/g, '%20');
    return `[${label.replace(/([[\]])/g, '\\$1')}](${safeUrl})`;
  }

  // Web pages Duck.ai lists in its search panel, in order and without repeats
  function collectSources(container) {
    const sources = new Map();
    container.querySelectorAll('a[href]').forEach(a => {
      if (a.closest(ANSWER_SELECTOR) || a.closest('[data-message-actions]') || !isWebLink(a.href)) return;
      if (!sources.has(a.href)) sources.set(a.href, a.textContent.trim() || hostOf(a.href));
    });
    return Array.from(sources, ([url, label]) => ({ url, label }));
  }

  function citationToMarkdown(button, sources) {
    const label = (button.querySelector('[data-citation-lead]') || button).textContent.trim();
    const source = sources.find(s => s.label === label || hostOf(s.url) === label.replace(/^www\./, ''));
    if (!label) return '';
    return source ? `(${linkTo(label, source.url)})` : `(${label})`;
  }

  // The highlighter renders one block element per line, without newline characters
  function readCode(codeEl) {
    const lines = Array.from(codeEl.children);
    const onePerLine = lines.length > 0 &&
      lines.every(el => el.classList.contains('block') || !getComputedStyle(el).display.startsWith('inline')) &&
      Array.from(codeEl.childNodes).every(n => n.nodeType !== Node.TEXT_NODE || !n.textContent.trim());
    if (onePerLine) return lines.map(el => el.textContent.replace(/\n$/, '')).join('\n');
    return codeEl.innerText || codeEl.textContent || '';
  }

  function codeBlockToMarkdown(pre) {
    const codeEl = pre.querySelector('code') || pre;
    const language = pre.closest('[data-language]')?.dataset.language ||
      (`${pre.className} ${codeEl.className}`.match(/language-([\w+#.-]+)/) || [])[1] || '';
    const code = readCode(codeEl).replace(/\u00a0/g, ' ').replace(/^\n+|\s+$/g, '');
    // The fence must be longer than any run of backticks inside the code
    const longestRun = Math.max(2, ...(code.match(/`+/g) || []).map(run => run.length));
    const fence = '`'.repeat(longestRun + 1);
    return `\n\n${fence}${language}\n${code}\n${fence}\n\n`;
  }

  function inlineCode(text) {
    if (!text) return '';
    return text.includes('`') ? `\`\` ${text} \`\`` : `\`${text}\``;
  }

  // Wrap text in a marker, keeping surrounding spaces outside it
  function wrap(text, marker) {
    const [, before, body, after] = text.match(/^(\s*)([\s\S]*?)(\s*)$/);
    return body ? `${before}${marker}${body}${marker}${after}` : text;
  }

  function listItemToMarkdown(li, inner) {
    const list = li.parentElement;
    let marker = '- ';
    if (list?.tagName === 'OL') {
      const items = Array.from(list.children).filter(el => el.tagName === 'LI');
      marker = `${(list.start || 1) + items.indexOf(li)}. `;
    }
    const body = tidy(inner).replace(/\n{2,}(?=(?:[-*]|\d+\.) )/g, '\n');
    return `\n${marker}${body.replace(/\n(?!\n)/g, `\n${' '.repeat(marker.length)}`)}`;
  }

  function rowToMarkdown(tr, ctx) {
    const cells = Array.from(tr.children).map(cell =>
      childrenToMarkdown(cell, ctx).trim().replace(/\s*\n\s*/g, '<br>').replace(/\|/g, '\\|'));
    const isFirstRow = tr.closest('table')?.querySelector('tr') === tr;
    return `\n| ${cells.join(' | ')} |${isFirstRow ? `\n|${' --- |'.repeat(cells.length)}` : ''}`;
  }

  function childrenToMarkdown(node, ctx) {
    return Array.from(node.childNodes).map(child => nodeToMarkdown(child, ctx)).join('');
  }

  function nodeToMarkdown(node, ctx) {
    if (node.nodeType === Node.TEXT_NODE) return node.textContent.replace(/\s+/g, ' ');
    if (node.nodeType !== Node.ELEMENT_NODE) return '';
    if (node.matches(CITATION_SELECTOR)) return citationToMarkdown(node, ctx.sources);
    if (node.matches(SKIP_SELECTOR) || (ctx.isFallback && node.matches(FALLBACK_SKIP_SELECTOR))) return '';

    const tag = node.tagName;
    if (tag === 'PRE') return codeBlockToMarkdown(node);
    if (tag === 'CODE') return inlineCode(node.textContent);
    if (tag === 'BR') return '\n';
    if (tag === 'HR') return '\n\n---\n\n';
    if (tag === 'TR') return rowToMarkdown(node, ctx);

    const inner = childrenToMarkdown(node, ctx);
    if (!inner.trim()) return inner ? ' ' : '';

    if (tag === 'A') return isWebLink(node.href) ? linkTo(inner.trim(), node.href) : inner;
    if (tag === 'STRONG' || tag === 'B' || node.dataset.streamdown === 'strong') return wrap(inner, '**');
    if (tag === 'EM' || tag === 'I') return wrap(inner, '*');
    if (tag === 'DEL' || tag === 'S') return wrap(inner, '~~');
    if (/^H[1-6]$/.test(tag)) return `\n\n${'#'.repeat(Number(tag[1]))} ${inner.trim()}\n\n`;
    if (tag === 'LI') return listItemToMarkdown(node, inner);
    if (tag === 'BLOCKQUOTE') return `\n\n${tidy(inner).replace(/^/gm, '> ').replace(/^> $/gm, '>')}\n\n`;
    return BLOCK_TAGS.has(tag) ? `\n\n${inner}\n\n` : inner;
  }

  // Normalise blank lines and stray spaces, leaving fenced code untouched
  function tidy(text) {
    return text
      .split(/(^[ \t>]*(`{3,})[^\n]*\n[\s\S]*?\n[ \t>]*\2$)/m)
      // split() also returns the captured fence; keep only prose (0) and code (1)
      .filter((_, i) => i % 3 !== 2)
      .map((part, i) => i % 2 ? part : part
        .replace(/[ \t]+\n/g, '\n')
        .replace(/\n (?=\S)/g, '\n')
        .replace(/\n{3,}/g, '\n\n'))
      .join('')
      .trim();
  }

  /** Markdown for one assistant message; empty until the answer itself starts. */
  function answerToMarkdown(container) {
    if (!container) return '';
    const answers = Array.from(container.querySelectorAll(ANSWER_SELECTOR));
    const isFallback = answers.length === 0;
    // While Duck.ai is loading or searching there is no answer element yet, so only
    // read the whole message once its copy button shows that an answer exists
    if (isFallback && (container === document.body || !container.querySelector('[data-copyairesponse]'))) return '';

    const ctx = { sources: collectSources(container), isFallback };
    const roots = isFallback ? [container] : answers;
    return tidy(roots.map(root => childrenToMarkdown(root, ctx)).join('\n\n'));
  }

  /** "Sources" list for a web-search answer, or an empty string. */
  function sourcesToMarkdown(container) {
    const sources = container ? collectSources(container) : [];
    if (sources.length === 0) return '';
    return `\n\n**Sources**\n\n${sources.map(s => `- ${linkTo(s.label, s.url)}`).join('\n')}`;
  }

  function commonPrefixLength(a, b) {
    const max = Math.min(a.length, b.length);
    let i = 0;
    while (i < max && a[i] === b[i]) i++;
    return i;
  }

  /**
   * The part of the current text that is safe to stream: what two successive
   * snapshots agree on, minus a code fence at its end. The page closes a block that
   * is still being written, so that fence may be replaced by more code.
   */
  function stablePrefix(previous, current) {
    return current.slice(0, commonPrefixLength(previous, current)).replace(/\n[ \t>]*`+[ \t]*\n*$/, '');
  }

  /**
   * Works out what still has to be sent when the page's final text differs from
   * what was already streamed. Sent text cannot be taken back, so this resumes
   * after the last passage both have in common instead of repeating the answer.
   */
  function remainingText(sent, final) {
    if (final.startsWith(sent)) return final.slice(sent.length);
    for (let size = Math.min(60, sent.length); size >= 12; size--) {
      const at = final.lastIndexOf(sent.slice(-size));
      if (at !== -1) return final.slice(at + size);
    }
    return final.slice(sent.length);
  }

  return { answerToMarkdown, sourcesToMarkdown, stablePrefix, remainingText };
})();
