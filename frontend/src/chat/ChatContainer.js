/**
 * Reusable ChatContainer component.
 * Combines MessageList and ChatInput and manages conversation state.
 * Can be mounted inside a full-screen page (variant: 'fullscreen') or side panel (variant: 'panel').
 */

import { createMessageList } from './MessageList.js';
import { createChatInput } from './ChatInput.js';
import { sendChatMessage } from '../services/chatService.js';

export function createChatContainer({ variant = 'fullscreen', role = 'employee', onNavigate } = {}) {
  const container = document.createElement('section');
  container.className = `chat-container chat-container--${variant}`;

  let messages = [];
  let thinking = false;

  const messageList = createMessageList({
    onSuggestionClick: (query) => handleSend(query),
    onNavigate,
  });

  const chatInput = createChatInput({
    onSend: (text) => handleSend(text),
  });

  container.appendChild(messageList.el);
  container.appendChild(chatInput.el);

  function render() {
    messageList.render(messages, { thinking });
    chatInput.setDisabled(thinking);
  }

  async function handleSend(text) {
    if (!text || thinking) return;
    const history = messages
      .filter((m) => m.role === 'user' || m.role === 'bot')
      .map((m) => ({
        role: m.role === 'user' ? 'user' : 'assistant',
        text: m.payload?.text || m.text || '',
      }));

    messages = [...messages, { role: 'user', text }];
    thinking = true;
    render();

    try {
      const reply = await sendChatMessage(text, history, { role });
      messages = [...messages, reply];
    } catch (err) {
      messages = [...messages, { role: 'error', text: err.message || 'Something went wrong.' }];
    } finally {
      thinking = false;
      render();
    }
  }

  function clear() {
    messages = [];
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
