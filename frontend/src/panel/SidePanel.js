/**
 * Collapsible Tookie Side Panel component.
 * Hosts `ChatContainer` with `variant: 'panel'` alongside the main portal workspace.
 */

import { createChatContainer } from '../chat/ChatContainer.js';

export function createSidePanel({ role = 'employee', onNavigate, onClose } = {}) {
  const aside = document.createElement('aside');
  aside.className = 'side-panel';
  aside.setAttribute('aria-label', 'Tookie Assistant Side Panel');

  const header = document.createElement('div');
  header.className = 'side-panel-header';
  header.innerHTML = `
    <div class="side-panel-title">
      <img src="/tookie-icon.png" alt="Tookie" class="side-panel-avatar" />
      <span>Tookie Assistant</span>
    </div>
    <div class="side-panel-actions">
      <button type="button" class="btn-secondary side-panel-new-btn" title="Start a new chat">New</button>
      <button type="button" class="btn-secondary side-panel-close-btn" aria-label="Close side panel" title="Close side panel">×</button>
    </div>
  `;

  const chat = createChatContainer({
    variant: 'panel',
    role,
    onNavigate,
  });

  aside.appendChild(header);
  aside.appendChild(chat.el);

  header.querySelector('.side-panel-new-btn').addEventListener('click', () => chat.clear());
  header.querySelector('.side-panel-close-btn').addEventListener('click', () => {
    setOpen(false);
    onClose?.();
  });

  function setOpen(open) {
    aside.classList.toggle('is-closed', !open);
  }

  return {
    el: aside,
    chat,
    setOpen,
  };
}
