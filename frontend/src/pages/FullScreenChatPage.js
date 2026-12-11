/**
 * Dedicated Full-Screen Chat Page.
 * Supports toggling the collapsible Tookie Side Panel and live navigation.
 */

import { createChatContainer } from '../chat/ChatContainer.js';
import { navigateToTarget } from '../navigation/navigator.js';
import { createSidePanel } from '../panel/SidePanel.js';
import { USE_MOCKS } from '../services/chatService.js';

const ICON_URL = new URL('../../public/tookie-icon.png', import.meta.url).href;

export function createFullScreenChatPage() {
  const page = document.createElement('div');
  page.className = 'fullscreen-page';

  let panelOpen = false;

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
        <button type="button" class="btn-secondary" id="toggle-panel-btn">Side Panel</button>
        <button type="button" class="btn-secondary" id="clear-chat-btn">New chat</button>
      </div>
    </div>
  `;

  const main = document.createElement('main');
  main.className = 'page-main';

  const handleNavigate = (nav) => navigateToTarget(nav);

  const sidePanel = createSidePanel({
    onNavigate: handleNavigate,
    onClose: () => setPanelOpen(false),
  });
  sidePanel.setOpen(false);

  const chat = createChatContainer({
    variant: 'fullscreen',
    onNavigate: handleNavigate,
  });

  main.appendChild(chat.el);
  main.appendChild(sidePanel.el);
  page.appendChild(header);
  page.appendChild(main);

  const toggleBtn = header.querySelector('#toggle-panel-btn');

  function setPanelOpen(open) {
    panelOpen = open;
    chat.el.hidden = open;
    sidePanel.setOpen(open);
    main.classList.toggle('page-main--panel', open);
    toggleBtn.textContent = open ? 'Full Screen' : 'Side Panel';
  }

  toggleBtn.addEventListener('click', () => setPanelOpen(!panelOpen));

  header.querySelector('#clear-chat-btn').addEventListener('click', () => {
    chat.clear();
    sidePanel.chat.clear();
  });

  return { el: page };
}
