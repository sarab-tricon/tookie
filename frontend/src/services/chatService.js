/**
 * Chat service for Tookie frontend.
 * Toggle USE_MOCKS to false once the backend /api/chat endpoint is ready.
 */

export const USE_MOCKS = true;

const API_BASE = 'http://localhost:4400';

/**
 * Sends a user message (and conversation history) and returns a bot reply object.
 * @param {string} text
 * @param {Array<{role: string, text: string}>} history
 * @param {{ role?: string }} [options]
 * @returns {Promise<{ role: 'bot', text: string, meta?: object }>}
 */
export async function sendChatMessage(text, history = [], options = {}) {
  if (USE_MOCKS) {
    await new Promise((r) => setTimeout(r, 250));
    return {
      role: 'bot',
      text: `Mock reply to: "${text}"\n\n(Connected to local mock service — rich reply renderers for sources, tables, and navigation cards will be wired in Task 3.)`,
    };
  }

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
    throw new Error(data.message || `Request failed (${res.status})`);
  }

  const replyText = data.answer?.text || data.reply || "I'm not sure how to help with that.";
  return {
    role: 'bot',
    text: replyText,
    meta: data,
  };
}
