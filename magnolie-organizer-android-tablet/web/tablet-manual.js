/* This page runs in the isolated handbook WebView, never in the organizer. */
(() => {
  'use strict';
  window.__MAGNOLIE_SPRACHE__ = new URLSearchParams(location.search).get('language');
  window.__MAGNOLIE_PLATFORM__ = 'tablet';
  window.webkit = {messageHandlers: {bruecke: {postMessage(text) {
    const message = JSON.parse(text);
    if (message.cmd === 'drucken' && typeof message.html === 'string') {
      window.HandbookPrint.postMessage(message.html);
    }
  }}}};
})();
