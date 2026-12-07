/**
 * Live navigation engine for Tookie.
 * Resolves route placeholders, switches portal views/tabs, scrolls to target fields,
 * and applies a visual highlight ring.
 */

const PLACEHOLDER_RE = /\{([a-zA-Z0-9_]+)\}/g;

/**
 * Extract any unresolved `{placeholder}` parameter names from a URL or template.
 * @param {string | null | undefined} url
 * @returns {string[]}
 */
export function extractPlaceholders(url) {
  if (!url) return [];
  const seen = new Set();
  for (const match of String(url).matchAll(PLACEHOLDER_RE)) {
    seen.add(match[1]);
  }
  return [...seen];
}

/**
 * Substitute route placeholders (`{loan_type}`, `{loan_stage}`, `{loan_id}`, etc.).
 * @param {string | null | undefined} link
 * @param {Record<string, string>} [params]
 * @returns {{ url: string, missingParams: string[] }}
 */
export function resolveNavUrl(link, params = {}) {
  if (!link) return { url: '', missingParams: [] };
  let resolved = String(link);
  for (const [key, rawVal] of Object.entries(params)) {
    const val = String(rawVal || '').trim();
    if (!val) continue;
    const formatted = key === 'loan_stage' ? val.toUpperCase() : val;
    resolved = resolved.replaceAll(`{${key}}`, formatted);
  }
  return {
    url: resolved,
    missingParams: extractPlaceholders(resolved),
  };
}

let activeHighlightTimer = null;

/**
 * Highlight and scroll to a DOM element matching `fieldSelector` inside `root`.
 * @param {ParentNode} root
 * @param {string | null | undefined} fieldSelector
 * @returns {boolean}
 */
export function highlightField(root, fieldSelector) {
  if (!root || !fieldSelector) return false;
  let target = null;
  try {
    target = root.querySelector(fieldSelector);
  } catch {
    return false;
  }
  if (!target) return false;

  root.querySelectorAll('.tookie-nav-highlight').forEach((el) => {
    el.classList.remove('tookie-nav-highlight');
  });

  target.scrollIntoView({ behavior: 'smooth', block: 'center' });
  target.classList.add('tookie-nav-highlight');
  if (typeof target.focus === 'function') {
    target.focus({ preventScroll: true });
  }

  if (activeHighlightTimer) clearTimeout(activeHighlightTimer);
  activeHighlightTimer = setTimeout(() => {
    target.classList.remove('tookie-nav-highlight');
  }, 3500);

  return true;
}

/**
 * Perform live navigation for a `navigate` block / payload.
 * @param {object} nav
 * @param {{ portal?: { openRoute: (url: string, nav?: object) => object }, root?: ParentNode }} [options]
 * @returns {{ ok: boolean, reason?: string, missingParams?: string[], url?: string, tabActivated?: boolean, highlighted?: boolean }}
 */
export function navigateToTarget(nav = {}, options = {}) {
  const { url, missingParams } = resolveNavUrl(nav.link, nav.params || {});
  if (missingParams.length > 0) {
    return {
      ok: false,
      reason: 'missing_params',
      missingParams,
      url,
    };
  }

  if (url && typeof window !== 'undefined' && window.history?.pushState) {
    try {
      window.history.pushState({ tookieNav: true, url }, '', url);
    } catch {
      // Ignore cross-origin or restricted history errors
    }
  }

  if (options.portal && typeof options.portal.openRoute === 'function') {
    const result = options.portal.openRoute(url, nav);
    return { ok: true, url, ...result };
  }

  const root = options.root || document;
  let tabActivated = false;
  if (nav.tab_selector) {
    try {
      const tabEl = root.querySelector(nav.tab_selector);
      if (tabEl) {
        tabEl.click();
        tabActivated = true;
      }
    } catch {
      // Ignore invalid selector
    }
  }

  const highlighted = highlightField(root, nav.field_selector);
  return { ok: true, url, tabActivated, highlighted };
}
