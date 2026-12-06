/**
 * Chat service for Tookie frontend.
 * Toggle USE_MOCKS to false once the backend /api/chat endpoint is ready.
 *
 * Reply shapes:
 *  - text_with_sources: { type: "text_with_sources", text, sources: [{ docName, section, lastUpdated }] }
 *  - table:             { type: "table", text, columns: [...], rows: [[...], ...] }
 *  - navigation:        { type: "navigation", text, navigation: { page, tab, field, meaning, link } }
 *  - error:             { type: "error", errorType: "not_found" | "api_error", message }
 */

export const USE_MOCKS = true;

const API_BASE = 'http://localhost:4400';

function mockReplyFor(text) {
  const q = String(text || '').toLowerCase();

  if (q.includes('error')) {
    return {
      type: 'error',
      errorType: 'api_error',
      message: 'The backend service returned an unexpected 503 error while querying loan data. Please try again in a moment.',
    };
  }

  if (q.includes('unknown') || q.includes('parental')) {
    return {
      type: 'error',
      errorType: 'not_found',
      message: 'I could not find any approved documentation or matching loan field for that request. Try rephrasing or asking about DSCR, open conditions, or loan fields.',
    };
  }

  if (q.includes('where is') || q.includes('find')) {
    return {
      type: 'navigation',
      text: 'I found the matching field in the loan portal.',
      navigation: {
        page: 'Loan Details (AL-1003)',
        tab: 'Conditions',
        field: 'Due Date (#conditionDueDate)',
        meaning: 'Target date by which the borrower or processor must satisfy the underwriting condition.',
        link: '/loans/AL-1003/conditions',
      },
    };
  }

  if (q.includes('loans') || q.includes('open conditions')) {
    return {
      type: 'table',
      text: 'Here are the current open underwriting conditions across active loans:',
      columns: ['Loan ID', 'Borrower', 'Program', 'Condition', 'Assigned To', 'Due Date', 'Status'],
      rows: [
        ['AL-1002', 'James Carter', 'Rental (DSCR)', 'Landlord policy naming Acme Lending', 'Marcus Reed', '2026-12-15', 'Open'],
        ['AL-1003', 'Priya Shah', 'Bridge', 'Order and review appraisal', 'Raj Patel', '2026-12-16', 'Open'],
        ['AL-1003', 'Priya Shah', 'Bridge', 'Two most recent months for Northgate Homes Inc', 'Emily Chen', '2026-12-13', 'Open'],
        ['AL-1004', 'Daniel Okafor', 'Ground-up construction', 'As-complete appraisal based on plans', 'Raj Patel', '2026-12-18', 'Open'],
        ['AL-1004', 'Daniel Okafor', 'Ground-up construction', 'Clear title commitment', 'Emily Chen', '2026-12-21', 'Open'],
      ],
    };
  }

  if (q.includes('formula') || q.includes('dscr')) {
    return {
      type: 'text_with_sources',
      text: 'DSCR (Debt Service Coverage Ratio) is calculated as Monthly Rental Income divided by total monthly PITIA (Principal & Interest at 7.5% over 30 years, plus monthly property taxes, insurance, and HOA dues). For purchases and rate-and-term refinances, DSCR must be at least 1.00; vacant units are counted at 90% of market rent.',
      sources: [
        {
          docName: 'rental-dscr-guide.md',
          section: 'DSCR Calculation & Minimums',
          lastUpdated: '2026-11-12',
        },
        {
          docName: 'credit-policy.md',
          section: 'Rental (DSCR) Program Eligibility',
          lastUpdated: '2026-11-20',
        },
      ],
    };
  }

  return {
    type: 'text_with_sources',
    text: `Here is a grounded overview for "${text}": Acme Lending supports Fix & Flip, Bridge, Rental (DSCR), and Ground-Up Construction loans, with underwriting rules verified against approved policy documents.`,
    sources: [
      {
        docName: 'company-overview-and-team.md',
        section: 'Loan Programs Overview',
        lastUpdated: '2026-10-30',
      },
    ],
  };
}

/**
 * Sends a user message and returns a normalized assistant reply payload.
 * @param {string} text
 * @param {Array<{role: string, text: string}>} history
 * @param {{ role?: string }} [options]
 * @returns {Promise<{ role: 'bot', payload: object }>}
 */
export async function sendChatMessage(text, history = [], options = {}) {
  if (USE_MOCKS) {
    await new Promise((r) => setTimeout(r, 250));
    return {
      role: 'bot',
      text: '',
      payload: mockReplyFor(text),
    };
  }

  try {
    const res = await fetch(`${API_BASE}/api/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        messages: [...history, { role: 'user', text }],
        role: options.role || 'employee',
      }),
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      return {
        role: 'bot',
        text: '',
        payload: {
          type: 'error',
          errorType: 'api_error',
          message: data.message || `Request failed (${res.status}).`,
        },
      };
    }

    if (data.answer) {
      return {
        role: 'bot',
        text: data.answer.text,
        payload: {
          type: 'text_with_sources',
          text: data.answer.text,
          sources: (data.answer.sources || []).map((s) => ({
            docName: s.title || s.doc || 'Document',
            section: s.quote || 'Verified quote',
            lastUpdated: s.lastUpdated || 'Verified',
          })),
        },
      };
    }

    return {
      role: 'bot',
      text: data.reply || "I'm not sure how to help with that.",
      payload: {
        type: 'text_with_sources',
        text: data.reply || "I'm not sure how to help with that.",
        sources: [],
      },
    };
  } catch (err) {
    return {
      role: 'bot',
      text: '',
      payload: {
        type: 'error',
        errorType: 'api_error',
        message: err.message || 'Unable to reach the Tookie backend.',
      },
    };
  }
}
