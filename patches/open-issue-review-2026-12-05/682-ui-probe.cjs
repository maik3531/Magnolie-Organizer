const assert = require('node:assert/strict');
  function terminText(wert, laenge) {
    return String(wert === undefined || wert === null ? "" : wert)
      .replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g, "").slice(0, laenge);
  }
  function saubereTerminUri(wert) {
    const uri = terminText(wert, 2048).trim();
    if (!uri || /[\r\n]/.test(uri)) return "";
    return uri;
  }
  function anbieterAusUri(wert) {
    const uri = saubereTerminUri(wert);
    if (!uri) return "unbekannt";
    if (/^file:/i.test(uri) || (!/^[a-z][a-z0-9+.-]*:/i.test(uri) && /^[/.~]/.test(uri))) {
      return "lokal";
    }
    let url;
    try { url = new URL(uri); } catch (_fehler) { return "unbekannt"; }
    const schema = url.protocol.toLowerCase();
    const host = url.hostname.toLowerCase().replace(/\.$/, "");
    if (!["http:", "https:", "webdav:", "webdavs:"].includes(schema)) return "unbekannt";
    if (host === "drive.google.com" || host.endsWith(".drive.google.com") ||
        host === "docs.google.com") return "Google Drive";
    if (host === "onedrive.live.com" || host.endsWith(".sharepoint.com") ||
        host.endsWith(".1drv.ms")) return "OneDrive";
    if (host === "dropbox.com" || host.endsWith(".dropbox.com")) return "Dropbox";
    if (["webdav:", "webdavs:"].includes(schema) || /\/(?:remote\.php\/dav|webdav)(?:\/|$)/i.test(url.pathname)) {
      return "Nextcloud/WebDAV";
    }
    return "Web";
  }
  function kalenderAnhangOeffnenErlaubt(anhang) {
    const uri = saubereTerminUri(anhang && anhang.uri);
    if (!uri || anhang.localOnly || !/^https:\/\//.test(uri) ||
      !["Web", "Google Drive", "OneDrive", "Dropbox"].includes(anbieterAusUri(uri))) return false;
    try {
      const url = new URL(uri);
      return url.protocol === "https:" && !!url.hostname && !url.username && !url.password;
    } catch (_fehler) { return false; }
  }
  function oeffneKalenderAnhang(anhang) {
    if (!kalenderAnhangOeffnenErlaubt(anhang)) return false;
    const uri = saubereTerminUri(anhang.uri);
    return oeffneSozial({ dienst: "custom", wert: uri, aktionArt: "url", aktionZiel: uri });
  }
  function oeffneSozial(eintrag) {
    if (!Bruecke.vorhanden) return nurImProgramm();
    Bruecke.sende({ cmd: "sozial", dienst: eintrag.dienst, wert: eintrag.wert,
      aktionArt: eintrag.aktionArt || "", aktionZiel: eintrag.aktionZiel || "",
      land: telefonHeimatland() });
    return true;
  }
const messages = [];
const Bruecke = {vorhanden:true, sende:message => messages.push(message)};
const telefonHeimatland = ()=>'Deutschland';
const base='https://example.test/document%20name?token='; const tail='&part=a%2Fb#page=2';
for(const length of [499,500,501,1000,2048]) {
  const uri=base+'a'.repeat(length-base.length-tail.length)+tail;
  assert.equal(oeffneKalenderAnhang({uri,localOnly:false}),true);
  assert.equal(messages.at(-1).wert,uri); assert.equal(messages.at(-1).aktionZiel,uri);
}
for(const uri of ['http://example.test/a','https://user:pw@example.test/a','file:///tmp/a','https://example.test/webdav/a']) assert.equal(oeffneKalenderAnhang({uri,localOnly:false}),false);
assert.equal(oeffneKalenderAnhang({uri:'https://example.test/a',localOnly:true}),false);
assert.equal(messages.length,5);
require('node:fs').writeFileSync('requests.json', JSON.stringify(messages));
console.log('10/10 UI scenarios (five exact bridge requests, five blocked)');
