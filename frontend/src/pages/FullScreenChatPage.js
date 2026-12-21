/**
 * Dedicated Full-Screen Chat Page.
 */

import { createChatContainer } from '../chat/ChatContainer.js';
import { navigateToTarget } from '../navigation/navigator.js';
import { USE_MOCKS } from '../services/chatService.js';

const ICON_URL = new URL('../../public/tookie-icon.png', import.meta.url).href;

export function createFullScreenChatPage() {
  const page = document.createElement('div');
  page.className = 'fullscreen-page';

  const header = document.createElement('header');
  header.className = 'page-header';
  header.innerHTML = `
    <div class="page-header-inner">
      <div class="brand">
        <div class="brand-avatar"><img src="${ICON_URL}" alt="Tookie"></div>
        <div>
          <h1 class="brand-title">Tookie</h1>
          <span class="brand-subtitle">Acme Lending Assistant</span>
        </div>
      </div>
      <div class="header-actions">
        <span class="mode-badge">${USE_MOCKS ? 'Mock mode' : 'Live API'}</span>
        <button type="button" class="btn-secondary" id="clear-chat-btn">New chat</button>
      </div>
    </div>
  `;

  const main = document.createElement('main');
  main.className = 'page-main';

  const handleNavigate = (nav) => navigateToTarget(nav);

  const chat = createChatContainer({
    variant: 'fullscreen',
    onNavigate: handleNavigate,
  });

  main.appendChild(chat.el);
  page.appendChild(header);
  page.appendChild(main);

  header.querySelector('#clear-chat-btn').addEventListener('click', () => {
    chat.clear();
  });

  return { el: page };
}
