"use strict";
const $ = selector => document.querySelector(selector);
const _ = text => text;
const DATEN = {}, gesperrt = false, internetVerwaltung = null;
let zettelTimer, internetStatusId = null, internetStatusManuell = false;
let internetStatusVersand = 0, finished = 0, changes = 0, calls = 0;
function internetStatusLesen() { ++finished; } // stop before any follow-up
const toast = $("#zettel");
new MutationObserver(records => changes += records.length).observe(toast, {childList:true});
const bind = App.internetAnzeigeDokument, receive = App.internetAnzeigeAntwort;
App.internetAnzeigeDokument = function(id) {
  bind.call(this, id);
  if (!anzeigeDokument) throw Error();
  internetKontoAnmeldung = internetKontoStartet = true;
  microsoftAnmeldeBuch = new WeakSet([DATEN]);
  const v = anzeigeVorgang = {
    document: anzeigeDokument, book: anzeigeBuch = crypto.randomUUID(),
    operation: crypto.randomUUID(), bezug: microsoftAnmeldeBuch
  };
  chrome.webview.postMessage(anzeigeRahmen(v, "S") +
    JSON.stringify({cmd:"internet_konto_anmelden", anbieter:"personal-ms"}));
};
App.internetAnzeigeAntwort = function(packet) {
  ++calls;
  return receive.call(this, packet);
};
window.check275 = expected => {
  const box = toast.getBoundingClientRect();
  return calls === expected && changes === expected && finished === expected &&
    (expected === 0
      ? !toast.textContent && !box.height && !!anzeigeVorgang
      : toast.innerText === "Microsoft account sign-in was cancelled." &&
        box.width > 0 && box.height > 0 && box.bottom <= innerHeight &&
        getComputedStyle(toast).visibility === "visible" &&
        !anzeigeVorgang && !microsoftAnmeldeBuch && !internetKontoStartet);
};
