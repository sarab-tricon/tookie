import { esc } from './htmlEscape.js';

/**
 * Renders a distinct, friendly warning/error box for not_found or api_error responses.
 * @param {{ errorType?: 'not_found' | 'api_error', message: string }} payload
 * @returns {HTMLElement}
 */
export function renderError(payload) {
  const isNotFound = payload.errorType === 'not_found';
  const wrap = document.createElement('div');
  wrap.className = `reply-card reply-error-card ${isNotFound ? 'reply-error--warn' : 'reply-error--api'}`;

  wrap.innerHTML = `
    <div class="error-title">${isNotFound ? 'Not found in docs or app' : 'Service error'}</div>
    <div class="error-message">${esc(payload.message || 'Something went wrong.')}</div>
  `;

  return wrap;
}
