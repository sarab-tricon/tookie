/**
 * Reusable message list component.
 * Renders user, bot, and system note messages with Tookie branding and typing state.
 */

const esc = (s) =>
  String(s ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

const SUGGESTIONS = [
  'Are Florida condos allowed for DSCR loans?',
  "What conditions are open on Priya Shah's loan?",
  'Pipeline by program',
  'What is the wire cutoff time?',
];

export function createMessageList({ onSuggestionClick } = {}) {
  const el = document.createElement('div');
  el.className = 'chat-messages';
  el.setAttribute('role', 'log');
  el.setAttribute('aria-live', 'polite');

  function render(messages, { thinking = false } = {}) {
    if (!messages.length && !thinking) {
      el.innerHTML = `
        <div class="chat-empty">
          <div class="chat-empty-avatar">
            <img src="/tookie-icon.png" alt="Tookie">
          </div>
          <h2>Ask Tookie anything about your loans</h2>
          <p>Ask policy questions, inspect live loan conditions, or explore your pipeline.</p>
          <div class="chat-suggestions">
            ${SUGGESTIONS.map((q) => `<button type="button" class="suggestion-chip" data-query="${esc(q)}">${esc(q)}</button>`).join('')}
          </div>
        </div>
      `;
      el.querySelectorAll('.suggestion-chip').forEach((btn) => {
        btn.addEventListener('click', () => onSuggestionClick?.(btn.dataset.query));
      });
      return;
    }

    const itemsHtml = messages
      .map((m) => {
        if (m.role === 'user') {
          return `<div class="msg-row msg-row-user"><div class="msg msg-user">${esc(m.text)}</div></div>`;
        }
        if (m.role === 'note' || m.role === 'error') {
          return `<div class="msg-row"><div class="msg msg-note">${esc(m.text)}</div></div>`;
        }
        return `
          <div class="msg-row msg-row-bot">
            <div class="bot-avatar"><img src="/tookie-icon.png" alt="Tookie"></div>
            <div class="msg msg-bot">${esc(m.text)}</div>
          </div>
        `;
      })
      .join('');

    const typingHtml = thinking
      ? `
        <div class="msg-row msg-row-bot">
          <div class="bot-avatar"><img src="/tookie-icon.png" alt="Tookie"></div>
          <div class="typing" aria-label="Tookie is thinking"><span></span><span></span><span></span></div>
        </div>
      `
      : '';

    el.innerHTML = itemsHtml + typingHtml;
    el.scrollTop = el.scrollHeight;
  }

  return { el, render };
}
