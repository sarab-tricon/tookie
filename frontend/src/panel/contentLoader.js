(() => {
  'use strict';
  if (window.__tookieExtensionLoaded) return;
  // The full-screen chat page is Tookie itself: no floating button or side panel on top of it.
  if (document.querySelector('meta[name="tookie-page"][content="fullscreen"]')) return;
  window.__tookieExtensionLoaded = true;

  const panelUrl = chrome.runtime.getURL('src/panel/injectPanel.js');
  import(panelUrl).catch((err) => {
    console.error('[Tookie] Failed to load panel module:', err);
  });
})();
