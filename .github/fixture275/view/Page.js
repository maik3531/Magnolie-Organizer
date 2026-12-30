"use strict";
const $ = selector => document.querySelector(selector);
const _ = text => text;
const DATEN = {}, gesperrt = false;
let internetVerwaltung = null;
let zettelTimer, internetStatusId = null, internetStatusManuell = false;
let internetStatusVersand = 0, finished = 0, changes = 0, calls = 0;
let reads = 0, renders = 0;
function internetKontenZeigen() { ++renders; }
const Bruecke = {
  sende(message, flag, extra, frame) {
    if (message.cmd === "eds_status") { ++finished; return true; } // local boundary
    if (message.cmd !== "internet_konten_status" || ++reads !== 1 ||
        frame !== anzeigeRahmen(anzeigeVorgang, "R")) throw Error();
    chrome.webview.postMessage(frame + JSON.stringify(message));
    return true;
  }
};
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
    JSON.stringify({cmd:"internet_konto_anmelden", anbieter:"personal-ms", email:"view275@example.invalid"}));
};
App.internetAnzeigeAntwort = function(packet) {
  ++calls;
  return receive.call(this, packet);
};
window.check275 = expected => {
  const box = toast.getBoundingClientRect();
  return calls === expected && reads === Math.min(1, expected) &&
    changes === +(expected === 2) && finished === changes && renders === changes &&
    (expected === 0
      ? !toast.textContent && !box.height && anzeigeAktiv(anzeigeVorgang) && internetKontoStartet
      : expected === 1
      ? !toast.textContent && !box.height && anzeigeAktiv(anzeigeVorgang) &&
        !internetKontoStartet && internetStatusId !== null
      : toast.innerText === "Microsoft account sign-in was cancelled." &&
        box.width > 0 && box.height > 0 && box.bottom <= innerHeight &&
        getComputedStyle(toast).visibility === "visible" &&
        !anzeigeVorgang && !microsoftAnmeldeBuch && !internetKontoStartet &&
        !internetKontoAnmeldung && internetStatusId === null && internetKontoTimer === null);
};
