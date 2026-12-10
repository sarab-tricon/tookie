(() => {
  'use strict';
  if (window.__tookieExtensionLoaded) return;
  window.__tookieExtensionLoaded = true;

  const panelUrl = chrome.runtime.getURL('src/panel/injectPanel.js');
  import(panelUrl).catch((err) => {
    console.error('[Tookie] Failed to load panel module:', err);
  });
})();
