import { esc } from './htmlEscape.js';

/**
 * Renders a summary line, row count badge, and horizontally scrollable data table.
 * @param {{ text?: string, columns?: string[], rows?: Array<Array<string|number>> }} payload
 * @returns {HTMLElement}
 */
export function renderTable(payload) {
  const columns = Array.isArray(payload.columns) ? payload.columns : [];
  const rows = Array.isArray(payload.rows) ? payload.rows : [];

  const wrap = document.createElement('div');
  wrap.className = 'reply-card reply-table-card';

  const head = document.createElement('div');
  head.className = 'reply-table-head';
  head.innerHTML = `
    <div class="reply-text">${esc(payload.text || 'Query results')}</div>
    <span class="row-count-badge">${rows.length} ${rows.length === 1 ? 'row' : 'rows'}</span>
  `;
  wrap.appendChild(head);

  if (!rows.length) {
    const empty = document.createElement('div');
    empty.className = 'reply-table-empty';
    empty.textContent = 'No matching records found.';
    wrap.appendChild(empty);
    return wrap;
  }

  const scroller = document.createElement('div');
  scroller.className = 'reply-table-scroll';
  scroller.innerHTML = `
    <table class="reply-table">
      <thead>
        <tr>${columns.map((c) => `<th>${esc(c)}</th>`).join('')}</tr>
      </thead>
      <tbody>
        ${rows
          .map(
            (row) =>
              `<tr>${row.map((cell) => `<td>${esc(cell)}</td>`).join('')}</tr>`,
          )
          .join('')}
      </tbody>
    </table>
  `;
  wrap.appendChild(scroller);

  return wrap;
}
