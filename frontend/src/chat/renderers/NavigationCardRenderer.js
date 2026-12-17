import { esc } from './htmlEscape.js';
import { extractPlaceholders, navigateToTarget, resolveNavUrl } from '../../navigation/navigator.js';

// Route parts the back end could not resolve are left empty for the user to fill in; guessing them
// (e.g. a default loan stage) could send someone to the wrong page.

/**
 * Renders an Ask-First navigation confirmation card with breadcrumb, optional
 * placeholder inputs for unresolved route params, and live navigation actions.
 * @param {{ text?: string, navigation: { page: string, tab?: string, field: string, meaning: string, link?: string, tab_selector?: string, field_selector?: string } }} payload
 * @param {{ onNavigate?: (nav: object) => object, onDismiss?: (nav: object) => void }} [handlers]
 * @returns {HTMLElement}
 */
export function renderNavigationCard(payload, handlers = {}) {
  const nav = payload.navigation || {};
  const parts = [nav.page, nav.tab, nav.field].filter(Boolean);
  const missingParams = extractPlaceholders(nav.link);

  const wrap = document.createElement('div');
  wrap.className = 'reply-card reply-nav-card';

  const paramsHtml = missingParams.length
    ? `
      <div class="nav-params-form">
        <div class="nav-params-label">Complete route details to open:</div>
        <div class="nav-params-grid">
          ${missingParams
            .map(
              (param) => `
            <label class="nav-param-field">
              <span>${esc(param)}</span>
              <input type="text" class="nav-param-input" data-param="${esc(param)}" value="" placeholder="${esc(param)}" />
            </label>`
            )
            .join('')}
        </div>
      </div>`
    : '';

  wrap.innerHTML = `
    ${payload.text ? `<div class="reply-text">${esc(payload.text)}</div>` : ''}
    <div class="nav-breadcrumb">
      ${parts.map((p) => `<span class="nav-crumb">${esc(p)}</span>`).join('<span class="nav-arrow">→</span>')}
    </div>
    <div class="nav-meaning">${esc(nav.meaning || '')}</div>
    ${paramsHtml}
    <div class="nav-actions">
      <button type="button" class="btn-primary nav-go-btn">Take me there</button>
      <button type="button" class="btn-secondary nav-dismiss-btn">No thanks</button>
    </div>
    <div class="nav-status" hidden></div>
  `;

  const goBtn = wrap.querySelector('.nav-go-btn');
  const dismissBtn = wrap.querySelector('.nav-dismiss-btn');
  const statusEl = wrap.querySelector('.nav-status');

  goBtn.addEventListener('click', () => {
    const params = {};
    wrap.querySelectorAll('.nav-param-input').forEach((input) => {
      params[input.dataset.param] = input.value.trim();
    });

    const { url, missingParams: stillMissing } = resolveNavUrl(nav.link, params);
    if (stillMissing.length > 0) {
      statusEl.hidden = false;
      statusEl.className = 'nav-status nav-status--warn';
      statusEl.textContent = `Please fill in: ${stillMissing.join(', ')}`;
      return;
    }

    const resolvedNav = { ...nav, link: url, params, missing_params: [] };
    const result = handlers.onNavigate
      ? handlers.onNavigate(resolvedNav)
      : navigateToTarget(resolvedNav);

    goBtn.disabled = true;
    dismissBtn.disabled = true;
    wrap.querySelectorAll('.nav-param-input').forEach((input) => {
      input.disabled = true;
    });

    statusEl.hidden = false;
    statusEl.className = 'nav-status nav-status--ok';
    const highlightNote = result?.highlighted ? ' and highlighted the target field' : '';
    statusEl.textContent = `Opened ${parts.join(' → ')}${url ? ` (${url})` : ''}${highlightNote}.`;
  });

  dismissBtn.addEventListener('click', () => {
    goBtn.disabled = true;
    dismissBtn.disabled = true;
    statusEl.hidden = false;
    statusEl.className = 'nav-status nav-status--muted';
    statusEl.textContent = 'Okay, staying on this screen.';
    handlers.onDismiss?.(nav);
  });

  return wrap;
}
