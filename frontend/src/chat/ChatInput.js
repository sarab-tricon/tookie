/**
 * Reusable sticky chat input bar.
 * Supports Enter to send, Shift+Enter for newline, and auto-resizing textarea.
 */

export function createChatInput({ onSend, placeholder = 'Ask Tookie a question or request a loan task...' } = {}) {
  const form = document.createElement('form');
  form.className = 'chat-input-bar';
  form.innerHTML = `
    <div class="chat-input-inner">
      <textarea
        class="chat-textarea"
        rows="1"
        placeholder="${placeholder}"
        aria-label="Message Tookie"
      ></textarea>
      <button type="submit" class="chat-send-btn">Send</button>
    </div>
  `;

  const textarea = form.querySelector('.chat-textarea');
  const sendBtn = form.querySelector('.chat-send-btn');

  function autoResize() {
    textarea.style.height = 'auto';
    textarea.style.height = `${Math.min(textarea.scrollHeight, 160)}px`;
  }

  function submit() {
    const value = textarea.value.trim();
    if (!value || textarea.disabled) return;
    textarea.value = '';
    autoResize();
    onSend?.(value);
  }

  textarea.addEventListener('input', autoResize);
  textarea.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  });
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    submit();
  });

  function setDisabled(disabled) {
    textarea.disabled = disabled;
    sendBtn.disabled = disabled;
    if (!disabled) textarea.focus();
  }

  function focus() {
    textarea.focus();
  }

  return { el: form, setDisabled, focus };
}
