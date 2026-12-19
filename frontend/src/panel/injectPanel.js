/**
 * Shadow DOM embedded chat panel for https://qa.toorakcapital.info/
 * Reuses ChatContainer, reply renderers, and chatService inside an isolated Shadow DOM.
 */

import { createChatContainer } from '../chat/ChatContainer.js';

const HOST_ID = 'tookie-extension-root';
const ICON_URL = new URL('../../public/tookie-icon.png', import.meta.url).href;
const APP_CSS_URL = new URL('../styles/app.css', import.meta.url).href;
const FULLSCREEN_URL =
  typeof chrome !== 'undefined' && chrome.runtime?.getURL
    ? chrome.runtime.getURL('public/index.html')
    : new URL('../../public/index.html', import.meta.url).href;

function mountTookiePanel() {
  if (document.getElementById(HOST_ID)) return;
  if (document.querySelector('meta[name="tookie-page"][content="fullscreen"]')) return; // full-screen page: no popup

  const host = document.createElement('div');
  host.id = HOST_ID;
  document.documentElement.appendChild(host);

  const shadow = host.attachShadow({ mode: 'open' });

  const link = document.createElement('link');
  link.rel = 'stylesheet';
  link.href = APP_CSS_URL;

  const style = document.createElement('style');
  style.textContent = `
    :host {
      all: initial;
      font-family: Inter, "Segoe UI", system-ui, -apple-system, sans-serif;
    }

    .tookie-fab-wrap {
      position: fixed;
      right: 20px;
      bottom: 20px;
      z-index: 2147483000;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 4px;
    }

    .tookie-fab-wrap[hidden] {
      display: none;
    }

    .tookie-fab {
      width: 58px;
      height: 58px;
      padding: 0;
      border-radius: 50%;
      border: 2px solid #0f172a;
      background: #ffffff;
      box-shadow: 0 10px 28px rgba(15, 23, 42, 0.25);
      cursor: pointer;
      overflow: hidden;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: transform 0.16s ease, box-shadow 0.16s ease;
    }

    .tookie-fab:hover {
      transform: scale(1.06);
      box-shadow: 0 14px 32px rgba(15, 23, 42, 0.32);
    }

    .tookie-fab img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }

    .tookie-fab-label {
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: #0f172a;
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 999px;
      padding: 2px 8px;
      box-shadow: 0 2px 8px rgba(15, 23, 42, 0.12);
    }

    .tookie-panel {
      position: fixed;
      top: 0;
      right: 0;
      width: 420px;
      max-width: 100vw;
      height: 100vh;
      z-index: 2147483000;
      background: #f7f8fa;
      border-left: 1px solid #cbd5e1;
      box-shadow: -12px 0 36px rgba(15, 23, 42, 0.2);
      display: flex;
      flex-direction: column;
      overflow: hidden;
      color: #1c2430;
    }

    .tookie-panel[hidden] {
      display: none;
    }

    .tookie-panel-header {
      flex: 0 0 auto;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 12px 14px;
      background: #ffffff;
      border-bottom: 1px solid #e2e8f0;
    }

    .tookie-panel-brand {
      display: flex;
      align-items: center;
      gap: 10px;
      min-width: 0;
    }

    .tookie-panel-brand img {
      width: 30px;
      height: 30px;
      border-radius: 50%;
      border: 1.5px solid #e2e8f0;
      object-fit: cover;
      flex-shrink: 0;
    }

    .tookie-panel-title {
      font-size: 14px;
      font-weight: 700;
      color: #0f172a;
      line-height: 1.2;
    }

    .tookie-panel-sub {
      font-size: 11px;
      color: #64748b;
    }

    .tookie-panel-actions {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-shrink: 0;
    }

    .tookie-panel-btn {
      border: 1px solid #cbd5e1;
      background: #f8fafc;
      color: #334155;
      border-radius: 7px;
      padding: 5px 9px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }

    .tookie-panel-btn:hover {
      background: #e2e8f0;
      color: #0f172a;
    }

    .tookie-panel-body {
      flex: 1 1 auto;
      min-height: 0;
      display: flex;
      flex-direction: column;
      padding: 0 12px;
    }

    /* Panel-specific adjustments for narrower 420px width */
    .chat-container--panel .chat-messages {
      padding: 14px 2px;
    }

    .chat-container--panel .msg {
      max-width: 88%;
    }

    .chat-container--panel .reply-card {
      max-width: calc(100% - 40px);
      padding: 10px 12px;
    }

    .chat-container--panel .reply-table-scroll {
      max-width: 100%;
      overflow-x: auto;
    }

    .chat-container--panel .chat-input-bar {
      padding: 8px 0 12px;
    }
  `;

  const fabWrap = document.createElement('div');
  fabWrap.className = 'tookie-fab-wrap';
  fabWrap.innerHTML = `
    <button type="button" class="tookie-fab" title="Open Tookie Assistant" aria-label="Open Tookie Assistant">
      <img src="${ICON_URL}" alt="Tookie">
    </button>
    <span class="tookie-fab-label">Tookie</span>
  `;

  const panel = document.createElement('aside');
  panel.className = 'tookie-panel';
  panel.hidden = true;
  panel.innerHTML = `
    <div class="tookie-panel-header">
      <div class="tookie-panel-brand">
        <img src="${ICON_URL}" alt="Tookie">
        <div>
          <div class="tookie-panel-title">Tookie</div>
          <div class="tookie-panel-sub">Loan Assistant</div>
        </div>
      </div>
      <div class="tookie-panel-actions">
        <button type="button" class="tookie-panel-btn" id="tookie-fullscreen-btn" title="Open Full Screen">Open Full Screen</button>
        <button type="button" class="tookie-panel-btn" id="tookie-close-btn" title="Collapse panel" aria-label="Collapse panel">✕</button>
      </div>
    </div>
    <div class="tookie-panel-body"></div>
  `;

  const chat = createChatContainer({ variant: 'panel' });
  panel.querySelector('.tookie-panel-body').appendChild(chat.el);

  function setOpen(open) {
    panel.hidden = !open;
    fabWrap.hidden = open;
  }

  fabWrap.querySelector('.tookie-fab').addEventListener('click', () => setOpen(true));
  panel.querySelector('#tookie-close-btn').addEventListener('click', () => setOpen(false));
  panel.querySelector('#tookie-fullscreen-btn').addEventListener('click', () => {
    window.open(FULLSCREEN_URL, '_blank', 'noopener');
  });

  shadow.appendChild(link);
  shadow.appendChild(style);
  shadow.appendChild(fabWrap);
  shadow.appendChild(panel);
}

mountTookiePanel();
