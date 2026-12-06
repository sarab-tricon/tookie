import { createFullScreenChatPage } from './pages/FullScreenChatPage.js';

const root = document.getElementById('app');
const page = createFullScreenChatPage();
root.appendChild(page.el);
