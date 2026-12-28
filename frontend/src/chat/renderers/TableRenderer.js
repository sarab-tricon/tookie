import { esc } from './htmlEscape.js';
import { columnFormatter } from './formatNumber.js';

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

  // One formatter per column (null = show as is). Formatted cells keep the raw value in `title` for hover.
  const formatters = columns.map((c, i) => columnFormatter(c, rows.map((r) => r[i])));
  const cell = (value, i) => {
    const f = formatters[i];
    if (f && typeof value === 'number' && Number.isFinite(value)) {
      return `<td class="num" title="${esc(value)}">${esc(f(value))}</td>`;
    }
    return `<td>${esc(value)}</td>`;
  };

  const scroller = document.createElement('div');
  scroller.className = 'reply-table-scroll';
  scroller.innerHTML = `
    <table class="reply-table">
      <thead>
        <tr>${columns.map((c, i) => `<th${formatters[i] ? ' class="num"' : ''}>${esc(c)}</th>`).join('')}</tr>
      </thead>
      <tbody>
        ${rows
          .map(
            (row) =>
              `<tr>${row.map((value, i) => cell(value, i)).join('')}</tr>`,
          )
          .join('')}
      </tbody>
    </table>
  `;
  wrap.appendChild(scroller);

  return wrap;
}
