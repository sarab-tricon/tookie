/**
 * Reusable ChatContainer component.
 * Combines MessageList and ChatInput and manages conversation state.
 * Can be mounted inside a full-screen page (variant: 'fullscreen') or side panel (variant: 'panel').
 */

import { createMessageList } from './MessageList.js';
import { createChatInput } from './ChatInput.js';
import { sendChatMessageStream, sendFeedback, blocksToText } from '../services/chatService.js';

export function createChatContainer({ variant = 'fullscreen', role = 'employee', onNavigate } = {}) {
  const container = document.createElement('section');
  container.className = `chat-container chat-container--${variant}`;

  let messages = [];
  let thinking = false;
  let thinkingStatus = '';
  let sessionId = null; // from the last reply; the server uses it to remember this chat

  // Engine switch: "hybrid" = structured tools first, model-written SQL if they cannot answer (default);
  // "builder" = structured tools only; "sqlgen" = model-written SQL only. Remembered per browser.
  const ENGINES = [
    { id: 'hybrid', label: 'Hybrid' },
    { id: 'builder', label: 'Builder' },
    { id: 'sqlgen', label: 'SQL generator' },
  ];
  const savedEngine = localStorage.getItem('tookie.engine');
  let engine = ENGINES.some((e) => e.id === savedEngine) ? savedEngine : 'hybrid';
  const engineToggle = document.createElement('div');
  engineToggle.className = 'engine-toggle';
  engineToggle.setAttribute('role', 'group');
  engineToggle.setAttribute('aria-label', 'Answer engine');
  engineToggle.innerHTML =
    '<span class="engine-toggle-label">Engine</span>' +
    ENGINES.map((e) => `<button type="button" class="engine-btn" data-engine="${e.id}">${e.label}</button>`).join('');
  function renderEngine() {
    engineToggle.querySelectorAll('.engine-btn').forEach((b) => {
      const on = b.dataset.engine === engine;
      b.classList.toggle('engine-btn--on', on);
      b.setAttribute('aria-pressed', String(on));
    });
  }
  engineToggle.addEventListener('click', (e) => {
    const btn = e.target.closest('.engine-btn');
    if (!btn) return;
    engine = btn.dataset.engine;
    localStorage.setItem('tookie.engine', engine);
    renderEngine();
  });
  renderEngine();

  const messageList = createMessageList({
    onSuggestionClick: (query) => handleSend(query),
    onNavigate,
    onFeedback: (msg, rating) => {
      msg.feedback = rating;
      render();
      sendFeedback({ traceId: msg.traceId, rating, sessionId });
    },
  });

  const chatInput = createChatInput({
    onSend: (text) => handleSend(text),
  });

  container.appendChild(messageList.el);
  container.appendChild(engineToggle);
  container.appendChild(chatInput.el);

  function render() {
    messageList.render(messages, { thinking, thinkingStatus });
    chatInput.setDisabled(thinking);
  }

  async function handleSend(text) {
    if (!text || thinking) return;
    const history = messages
      .filter((m) => m.role === 'user' || m.role === 'bot')
      .map((m) => ({
        role: m.role === 'user' ? 'user' : 'assistant',
        text: m.role === 'user' ? m.text : blocksToText(m.blocks),
      }));

    messages = [...messages, { role: 'user', text }];
    thinking = true;
    thinkingStatus = 'Thinking…';
    render();

    try {
      const reply = await sendChatMessageStream(
        text,
        history,
        { role, engine, sessionId },
        (statusText) => {
          thinkingStatus = statusText;
          render();
        },
      );
      if (reply.sessionId) sessionId = reply.sessionId;
      messages = [...messages, reply];
    } catch (err) {
      messages = [...messages, { role: 'error', text: err.message || 'Something went wrong.' }];
    } finally {
      thinking = false;
      thinkingStatus = '';
      render();
    }
  }

  function clear() {
    messages = [];
    sessionId = null; // a new chat starts a new server-side memory
    thinking = false;
    render();
    chatInput.focus();
  }

  render();

  return {
    el: container,
    clear,
    sendMessage: handleSend,
  };
}
