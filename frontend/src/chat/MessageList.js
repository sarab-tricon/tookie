/**
 * Reusable message list component.
 * Renders each bot reply's blocks (text, table, navigate, error) with modular reply renderers.
 */

import { esc } from './renderers/htmlEscape.js';
import { renderTextWithSources } from './renderers/TextWithSourcesRenderer.js';
import { renderTable } from './renderers/TableRenderer.js';
import { renderNavigationCard } from './renderers/NavigationCardRenderer.js';
import { renderError } from './renderers/ErrorRenderer.js';

const ICON_URL = new URL('../../public/tookie-icon.png', import.meta.url).href;

const SUGGESTIONS = [
  'Show loans with current UPB above 500,000',
  'Which loans are in Texas? Show city too',
  'Where is the General Waiver Request field?',
  'What does funding date mean?',
];

/** Renders one reply block. `caption` is a preceding text block folded into the card. */
function renderBlock(block, caption, handlers) {
  switch (block.type) {
    case 'table':
      return renderTable({ text: caption, columns: block.columns, rows: block.rows });
    case 'navigate':
      return renderNavigationCard({ text: caption, navigation: block }, handlers);
    case 'error':
      return renderError({ message: block.text, errorType: block.errorType });
    default:
      return renderTextWithSources({ text: block.text || '', sources: block.sources });
  }
}

/**
 * Renders a reply's blocks as a stack of cards. A text block directly before a table or
 * navigate block becomes that card's caption instead of a separate card.
 */
function renderBlocks(blocks, handlers) {
  const stack = document.createElement('div');
  stack.className = 'reply-blocks';
  for (let i = 0; i < blocks.length; i++) {
    const block = blocks[i];
    const next = blocks[i + 1];
    const folds = block.type === 'text' && !block.sources?.length && (next?.type === 'table' || next?.type === 'navigate');
    if (folds) continue; // shown as the caption of the next block
    const prev = blocks[i - 1];
    const caption = (block.type === 'table' || block.type === 'navigate') && prev?.type === 'text' && !prev.sources?.length ? prev.text : '';
    stack.appendChild(renderBlock(block, caption, handlers));
  }
  return stack;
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

      const blocks = Array.isArray(m.blocks) && m.blocks.length
        ? m.blocks
        : [{ type: 'error', text: m.text || 'Something went wrong.' }];

      row.appendChild(renderBlocks(blocks, { onNavigate }));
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
