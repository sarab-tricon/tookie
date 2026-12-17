/**
 * Chat service for Tookie frontend.
 *
 * Talks to POST /api/chat on the back end and returns the shared reply format
 * (see contracts/chat-api.md):  { role: 'bot', blocks: [...], sessionId?: string }
 *
 * Block types:
 *  - text:     { type: "text", text, sources?: [{ docName, section, lastUpdated }] }
 *  - table:    { type: "table", columns: [...], rows: [[...], ...] }
 *  - navigate: { type: "navigate", page, tab, field, meaning, link }
 *  - error:    { type: "error", text, errorType?: "not_found" | "api_error" }
 *
 * Open the page with ?mock=1 to use canned replies without the back end.
 */

export const USE_MOCKS = new URLSearchParams(window.location.search).has('mock');

// Back end address. Override per browser with: localStorage.setItem('tookie.apiBase', 'http://host:4400')
const API_BASE = (typeof localStorage !== 'undefined' && localStorage.getItem('tookie.apiBase')) || 'http://localhost:4400';

const errorBlocks = (text, errorType = 'api_error') => [{ type: 'error', text, errorType }];

function mockReplyFor(text) {
  const q = String(text || '').toLowerCase();

  if (q.includes('error')) {
    return errorBlocks('The backend service returned an unexpected 503 error while querying loan data. Please try again in a moment.');
  }

  if (q.includes('unknown') || q.includes('parental')) {
    return errorBlocks(
      'I could not find any approved documentation or matching loan field for that request. Try rephrasing or asking about loans or loan fields.',
      'not_found',
    );
  }

  if (q.includes('where is') || q.includes('find')) {
    return [
      { type: 'text', text: 'I found the matching field in the loan portal.' },
      {
        type: 'navigate',
        page: 'Loan Detail',
        tab: 'Loan Details',
        field: 'General Waiver Request',
        meaning: 'Button on the Loan Detail page to submit a general waiver request for the loan.',
        link: '/loan/createLoan/BridgeLoan/PRE/L-1003',
      },
    ];
  }

  if (q.includes('loans') || q.includes('upb') || q.includes('texas')) {
    return [
      { type: 'text', text: 'Found 3 loans with current UPB above 500,000.' },
      {
        type: 'table',
        columns: ['toorak_loan_id', 'loan_status', 'current_upb', 'servicer'],
        rows: [
          ['L-1001', 'Funded', 725000, 'Servicer A'],
          ['L-1004', 'Funded', 610500, 'Servicer B'],
          ['L-1009', 'Pending', 530000, 'Servicer A'],
        ],
      },
    ];
  }

  return [
    {
      type: 'text',
      text: `Here is a sample answer for "${text}" from the knowledge base.`,
      sources: [
        { docName: 'Derived Fields Formulas and their Dependencies on the other formulas', section: 'Total cash requirement', lastUpdated: '2026-09-09' },
      ],
    },
  ];
}

/** Plain text of a reply, used as chat history for the model. */
export function blocksToText(blocks = []) {
  return blocks
    .filter((b) => b.type === 'text' || b.type === 'error')
    .map((b) => b.text)
    .filter(Boolean)
    .join('\n');
}

/**
 * Sends a user message and returns the assistant reply.
 * @param {string} text
 * @param {Array<{role: string, text: string}>} history
 * @param {{ role?: string, engine?: 'builder' | 'sqlgen' | 'hybrid', sessionId?: string | null }} [options]
 *   sessionId: from the previous reply; lets the server remember the chat (follow-ups like "now only Florida").
 * @returns {Promise<{ role: 'bot', blocks: object[], sessionId?: string }>}
 */
export async function sendChatMessage(text, history = [], options = {}) {
  if (USE_MOCKS) {
    await new Promise((r) => setTimeout(r, 250));
    return { role: 'bot', blocks: mockReplyFor(text) };
  }

  try {
    const res = await fetch(`${API_BASE}/api/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        messages: [...history, { role: 'user', text }],
        role: options.role || 'employee',
        engine: options.engine || 'hybrid',
        ...(options.sessionId ? { session_id: options.sessionId } : {}),
      }),
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      return { role: 'bot', blocks: errorBlocks(data.message || `Request failed (${res.status}).`) };
    }
    if (!Array.isArray(data.blocks) || data.blocks.length === 0) {
      return { role: 'bot', blocks: errorBlocks('The assistant sent an empty reply.') };
    }
    return { role: 'bot', blocks: data.blocks, sessionId: data.session_id || options.sessionId || undefined };
  } catch {
    return { role: 'bot', blocks: errorBlocks('Unable to reach the Tookie back end.') };
  }
}
