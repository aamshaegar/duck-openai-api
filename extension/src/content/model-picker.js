/**
 * Selects a model and mode in Duck.ai and confirms the changes took effect.
 *
 * Every model row carries data-testid="model-picker-row-<model id>", aria-checked for the
 * selected model and aria-disabled when the plan does not include it.
 */

globalThis.DuckBridgeModelPicker = (() => {
  const { SELECTORS, queryFallback } = globalThis.DuckBridgeSelectors;
  const ROW_PREFIX = 'model-picker-row-';
  // Backend name for "leave the tab's model as it is"
  const SELECTED_MODEL = 'duck-selected';

  async function waitFor(check, timeoutMs) {
    const start = Date.now();
    for (;;) {
      const result = check();
      if (result || Date.now() - start >= timeoutMs) return result;
      await new Promise(r => setTimeout(r, 50));
    }
  }

  const getRows = () => [...document.querySelectorAll(`[data-testid^="${ROW_PREFIX}"]`)];
  const rowId = (row) => row.dataset.testid.slice(ROW_PREFIX.length);
  const isLocked = (row) => row.disabled || row.getAttribute('aria-disabled') === 'true';
  const getChecked = () => getRows().find(row => row.getAttribute('aria-checked') === 'true');

  async function openPicker(timeoutMs) {
    if (getRows().length) return true;
    const button = await waitFor(() => queryFallback(SELECTORS.modelPickerButton), timeoutMs);
    if (!button) return false;
    button.click();
    return waitFor(() => getRows().length > 0, 2000);
  }

  async function closePicker() {
    if (!getRows().length) return;
    queryFallback(SELECTORS.modelPickerButton)?.click();
    await waitFor(() => !getRows().length, 1000);
  }

  // Returns the id of the model in use. Throws rather than answer with another model,
  // which could cost more than the one asked for.
  async function selectModel(target, timeoutMs = 5000) {
    const opened = await openPicker(timeoutMs);

    if (target === SELECTED_MODEL) {
      const checked = getChecked();
      const id = checked ? rowId(checked) : null;
      await closePicker();
      return id;
    }

    if (!opened) {
      throw { code: "duck_ui_changed", message: "Could not open Duck.ai's model picker, so the model could not be selected." };
    }

    const row = getRows().find(r => rowId(r) === target);
    if (!row || isLocked(row)) {
      const available = getRows().filter(r => !isLocked(r)).map(rowId).join(', ');
      await closePicker();
      throw {
        code: "duck_model_unavailable",
        message: `Duck.ai does not offer '${target}' in this tab. It may need a subscription. Available: ${available || 'none'}.`
      };
    }

    if (row.getAttribute('aria-checked') !== 'true') {
      row.click();
      // Duck.ai closes the menu after a choice; open it again to read the result
      await waitFor(() => !getRows().length, 1000);
      await openPicker(timeoutMs);
      const selected = await waitFor(() => {
        const checked = getChecked();
        return checked && rowId(checked) === target;
      }, 2000);
      if (!selected) {
        await closePicker();
        throw { code: "duck_ui_changed", message: `Duck.ai did not switch to '${target}'.` };
      }
    }

    await closePicker();
    return target;
  }

  // Duck.ai always lists modes in this order and leaves out extended or reasoning when
  // unavailable. Position is used because the labels depend on the page's language.
  const MODES_FROM_LAST = ['fast', 'reasoning', 'extended'];
  const getModeRows = () => [...document.querySelectorAll('[role="menu"] [role="menuitemradio"]')]
    .filter(row => !row.dataset.testid).reverse();
  const checkedMode = () =>
    MODES_FROM_LAST[getModeRows().findIndex(row => row.getAttribute('aria-checked') === 'true')];

  async function toggleModeMenu(open) {
    if (getModeRows().length > 0 === open) return true;
    queryFallback(SELECTORS.modeButton)?.click();
    return waitFor(() => getModeRows().length > 0 === open, 1500);
  }

  // Returns the mode in use, or null for a model without modes. Throws rather than
  // leave a mode on that uses the allowance faster than the one asked for.
  async function selectMode(target = 'fast') {
    const button = await waitFor(() => queryFallback(SELECTORS.modeButton), 1000);
    if (!button) {
      if (target === 'fast') return null;
      throw { code: "duck_mode_unavailable", message: `This model has no '${target}' mode on Duck.ai.` };
    }
    if (!await toggleModeMenu(true)) {
      throw { code: "duck_ui_changed", message: "Could not open Duck.ai's mode menu, so the mode could not be selected." };
    }

    if (checkedMode() !== target) {
      const row = getModeRows()[MODES_FROM_LAST.indexOf(target)];
      if (!row || isLocked(row)) {
        await toggleModeMenu(false);
        throw { code: "duck_mode_unavailable", message: `Duck.ai does not offer '${target}' mode for this model in this tab. ${target === 'extended' ? 'It needs Duck.ai Pro.' : ''}`.trim() };
      }
      row.click();
      await waitFor(() => !getModeRows().length, 1000);
      await toggleModeMenu(true);
      if (!await waitFor(() => checkedMode() === target, 2000)) {
        await toggleModeMenu(false);
        // Without Pro, the extended row can be shown but only opens an upgrade prompt
        if (target === 'extended') {
          throw { code: "duck_mode_unavailable", message: "Duck.ai did not switch to 'extended' mode. It needs Duck.ai Pro." };
        }
        throw { code: "duck_ui_changed", message: `Duck.ai did not switch to '${target}' mode.` };
      }
    }

    await toggleModeMenu(false);
    return target;
  }

  return { selectModel, selectMode };
})();
