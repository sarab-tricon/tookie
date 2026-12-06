import { esc } from './htmlEscape.js';

/**
 * Renders grounded answer text with compact source badges/cards.
 * @param {{ text: string, sources?: Array<{ docName: string, section: string, lastUpdated?: string }> }} payload
 * @returns {HTMLElement}
 */
export function renderTextWithSources(payload) {
  const wrap = document.createElement('div');
  wrap.className = 'reply-card reply-text-sources';

  const body = document.createElement('div');
  body.className = 'reply-text';
  body.textContent = payload.text || '';
  wrap.appendChild(body);

  const sources = Array.isArray(payload.sources) ? payload.sources : [];
  if (sources.length) {
    const sourcesEl = document.createElement('div');
    sourcesEl.className = 'source-list';
    sourcesEl.innerHTML = `
      <div class="source-list-label">Sources (${sources.length})</div>
      <div class="source-badges">
        ${sources
          .map(
            (s) => `
            <div class="source-badge">
              <span class="source-doc">${esc(s.docName)}</span>
              <span class="source-sep">·</span>
              <span class="source-sec">${esc(s.section)}</span>
              ${s.lastUpdated ? `<span class="source-date">Updated ${esc(s.lastUpdated)}</span>` : ''}
            </div>
          `,
          )
          .join('')}
      </div>
    `;
    wrap.appendChild(sourcesEl);
  }

  return wrap;
}
