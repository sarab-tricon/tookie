/**
 * Reusable message list component.
 * Dispatches bot message payloads to modular reply renderers.
 */

import { esc } from './renderers/htmlEscape.js';
import { renderTextWithSources } from './renderers/TextWithSourcesRenderer.js';
import { renderTable } from './renderers/TableRenderer.js';
import { renderNavigationCard } from './renderers/NavigationCardRenderer.js';
import { renderError } from './renderers/ErrorRenderer.js';

const ICON_URL = new URL('../../public/tookie-icon.png', import.meta.url).href;

const SUGGESTIONS = [
  'What is the DSCR formula?',
  'Show loans with open conditions',
  'Where is the condition due date?',
  'Unknown policy: parental leave',
];

function renderPayload(payload, handlers) {
  switch (payload?.type) {
    case 'text_with_sources':
      return renderTextWithSources(payload);
    case 'table':
      return renderTable(payload);
    case 'navigation':
      return renderNavigationCard(payload, handlers);
    case 'error':
      return renderError(payload);
    default:
      return renderTextWithSources({ text: payload?.text || '' });
  }
}

export function createMessageList({ onSuggestionClick, onNavigate } = {}) {
  const el = document.createElement('div');
  el.className = 'chat-messages';
  el.setAttribute('role', 'log');
  el.setAttribute('aria-live', 'polite');

  function render(messages, { thinking = false } = {}) {
    el.innerHTML = '';

    if (!messages.length && !thinking) {
      const empty = document.createElement('div');
      empty.className = 'chat-empty';
      empty.innerHTML = `
        <div class="chat-empty-avatar">
          <img src="${ICON_URL}" alt="Tookie">
        </div>
        <h2>Ask Tookie anything about your loans</h2>
        <p>Ask policy questions, inspect live loan conditions, or locate fields in the portal.</p>
        <div class="chat-suggestions">
          ${SUGGESTIONS.map((q) => `<button type="button" class="suggestion-chip" data-query="${esc(q)}">${esc(q)}</button>`).join('')}
        </div>
      `;
      empty.querySelectorAll('.suggestion-chip').forEach((btn) => {
        btn.addEventListener('click', () => onSuggestionClick?.(btn.dataset.query));
      });
      el.appendChild(empty);
      return;
    }

    for (const m of messages) {
      if (m.role === 'user') {
        const row = document.createElement('div');
        row.className = 'msg-row msg-row-user';
        const bubble = document.createElement('div');
        bubble.className = 'msg msg-user';
        bubble.textContent = m.text;
        row.appendChild(bubble);
        el.appendChild(row);
        continue;
      }

      if (m.role === 'note') {
        const row = document.createElement('div');
        row.className = 'msg-row';
        const bubble = document.createElement('div');
        bubble.className = 'msg msg-note';
        bubble.textContent = m.text;
        row.appendChild(bubble);
        el.appendChild(row);
        continue;
      }

      const row = document.createElement('div');
      row.className = 'msg-row msg-row-bot';
      const avatar = document.createElement('div');
      avatar.className = 'bot-avatar';
      avatar.innerHTML = `<img src="${ICON_URL}" alt="Tookie">`;
      row.appendChild(avatar);

      const payload = m.payload || (m.role === 'error'
        ? { type: 'error', errorType: 'api_error', message: m.text }
        : { type: 'text_with_sources', text: m.text || '' });

      row.appendChild(renderPayload(payload, { onNavigate }));
      el.appendChild(row);
    }

    if (thinking) {
      const row = document.createElement('div');
      row.className = 'msg-row msg-row-bot';
      row.innerHTML = `
        <div class="bot-avatar"><img src="${ICON_URL}" alt="Tookie"></div>
        <div class="typing" aria-label="Tookie is thinking"><span></span><span></span><span></span></div>
      `;
      el.appendChild(row);
    }

    el.scrollTop = el.scrollHeight;
  }

  return { el, render };
}
