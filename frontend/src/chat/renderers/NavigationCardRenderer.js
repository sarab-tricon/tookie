import { esc } from './htmlEscape.js';

/**
 * Renders an Ask-First navigation confirmation card with breadcrumb and action buttons.
 * @param {{ text?: string, navigation: { page: string, tab?: string, field: string, meaning: string, link?: string } }} payload
 * @param {{ onNavigate?: (nav: object) => void, onDismiss?: (nav: object) => void }} [handlers]
 * @returns {HTMLElement}
 */
export function renderNavigationCard(payload, handlers = {}) {
  const nav = payload.navigation || {};
  const parts = [nav.page, nav.tab, nav.field].filter(Boolean);

  const wrap = document.createElement('div');
  wrap.className = 'reply-card reply-nav-card';

  wrap.innerHTML = `
    ${payload.text ? `<div class="reply-text">${esc(payload.text)}</div>` : ''}
    <div class="nav-breadcrumb">
      ${parts.map((p) => `<span class="nav-crumb">${esc(p)}</span>`).join('<span class="nav-arrow">→</span>')}
    </div>
    <div class="nav-meaning">${esc(nav.meaning || '')}</div>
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
    goBtn.disabled = true;
    dismissBtn.disabled = true;
    statusEl.hidden = false;
    statusEl.className = 'nav-status nav-status--ok';
    statusEl.textContent = `Navigation queued: ${parts.join(' → ')}${nav.link ? ` (${nav.link})` : ''} — live screen navigation will be wired in Task 5.`;
    handlers.onNavigate?.(nav);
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
