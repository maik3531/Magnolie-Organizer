// Fixture-only startup. Production normalization, form, save queue and ACK handler.
const locales = Object.keys(pairs);
const skip = {datum:"2032-01-08", ersatz:""};
const move = {datum:"2032-01-15", ersatz:"2032-01-17"};
const states = [[], [skip], [skip, move], [move], []];
let opened, startDisk, startPlain, phase, mode, pos = 0, pending, lastId = 0, diskBefore, retry = false;
let currentForm, changes = 0, staleRejected = false;
const receipts = [];
const status = document.getElementById("status-speicher");
const check = (v, msg) => { if (!v) throw Error(msg + " " + [phase,pos,mode].join("/")); };
const same = (a,b) => JSON.stringify(a) === JSON.stringify(b);
const series = lang => DATEN.muelltermine.find(t => t.id === "fixture-" + lang);
function verify(lang, level, render) {
  const t = series(lang);
  check(t && t.von === "2032-01-01" && t.intervallTage === 7 && t.name === "Test " + lang, "series");
  check(same(t.muellAusnahmen || [], states[level]), "exact exceptions");
  const occurs = day => muelltermineAm(day).filter(x => x.id === t.id).length;
  check(occurs("2032-01-01") === 1 && occurs("2032-01-22") === 1, "other occurrences");
  check(occurs(skip.datum) === Number(![1,2].includes(level)), "skipped day");
  check(occurs(move.datum) === Number(![2,3].includes(level)), "moved day");
  check(occurs(move.ersatz) === Number([2,3].includes(level)), "replacement");
  if (!render) return;
  check(MagnolieI18n.setLocale(lang) === lang.replace("_","-").toLowerCase(), "locale");
  const form = muellAusnahmenBedienung(t, () => { changes++; planeSpeichern(); });
  document.body.append(form);
  form.open = true;
  const labels = [...form.querySelectorAll(".formzeile label")];
  const fields = [...form.querySelectorAll(".formzeile input")];
  check(labels.length === 3 && fields.length === 3 &&
    labels.every((l,i) => l.control === fields[i] && fields[i].labels[0] === l), "bindings");
  check(fields[0].type === mode && fields[2].type === mode &&
    labels[0].textContent === pairs[lang][0] && labels[2].textContent === pairs[lang][1], "labels/mode");
  const actual = [...form.lastElementChild.querySelectorAll("span")].map(s=>s.textContent);
  check(same(actual, states[level].map(x => datumAnzeige(x.datum) +
    (x.ersatz ? " → " + datumAnzeige(x.ersatz) : ""))), "displayed list");
  return form;
}
function edit() {
  const lang = locales[pos];
  const form = currentForm = verify(lang, phase, true);
  const fields = [...form.querySelectorAll(".formzeile input")];
  const fill = (field, iso) => {
    check(!field.disabled, "disabled input");
    field.focus();
    field.value = mode === "text" ? iso.split("-").reverse().join(".") : iso;
    for (const name of ["input","change"]) field.dispatchEvent(new Event(name, {bubbles:true}));
    field.blur();
    check(datumswert(field) === iso, "date parsing");
  };
  if (phase < 2) {
    fill(fields[0], phase === 0 ? skip.datum : move.datum);
    if (phase === 1) {
      fields[1].click();
      fill(fields[2], move.ersatz);
    }
    const save = form.querySelector(":scope > button");
    check(save.textContent === _("Save"), "save button");
    save.click();
  } else {
    const restore = form.lastElementChild.querySelector("button");
    check(restore.textContent === _("Restore"), "restore button");
    restore.click();
  }
  check(changes === pos + 1 && speicherTimer !== null && !status.classList.contains("ok"), "scheduled");
  verify(lang, phase+1, false);
  // A stale epoch must trigger native rejection without changing the prior file.
  if (!phase && !pos) DATEN.syncEpoch = "stale-test-epoch";
  // Exercise an untouched debounce timer on the first row of each phase.
  if (pos > 0) speichereJetzt();
}
const receive = App.gespeichert.bind(App);
App.gespeichert = ack => {
  try {
    const job = laufenderSpeicher;
    check(job && ack.id === job.id && ack.id > lastId && !pending, "ACK id");
    lastId = ack.id;
    receive({...ack, id: ack.id + 100000, ok:true});
    check(laufenderSpeicher === job && !status.classList.contains("ok"), "unrelated ACK accepted");
    receive(ack);
    check(!laufenderSpeicher, "ACK pending");
    if (!phase && !pos && !retry) {
      check(ack.ok === false && ack.committed !== true && !!ack.fehler &&
        !status.classList.contains("ok") && letzterSpeicherText === null, "expected negative ACK");
      pending = {rejected:true, id:ack.id};
      return;
    }
    check(ack.ok === true && ack.committed === true && ack.repairPending === false &&
      /^[a-f0-9]{64}$/.test(ack.standSha256) && status.classList.contains("ok") &&
      letzterSpeicherText === job.text && letzterSpeicherSha256 === ack.standSha256, "unconfirmed " + JSON.stringify(ack));
    receive({id:ack.id, ok:false, fehler:"duplicate"});
    check(status.classList.contains("ok") && letzterSpeicherText === job.text, "duplicate ACK applied");
    pending = {id:ack.id, hash:ack.standSha256, lang:locales[pos], text:job.text};
  } catch (e) { errors380.push(String(e)); }
};
const init = App.init.bind(App);
const send = Bruecke.sende.bind(Bruecke);
const dialog = {route:null, locked:false, modal:false, submitted:0, closed:false};
const visible = node => !!(node && node.getClientRects().length &&
  getComputedStyle(node).visibility === "visible" && !node.closest("[inert]"));
Bruecke.sende = (request, ...rest) => {
  if (request?.cmd === "entsperren") {
    check(dialog.modal && dialog.route && gesperrt && !dialog.submitted, "unexpected unlock");
    dialog.submitted++;
  }
  if (request?.cmd === "speichern") check(dialog.closed && !gesperrt,"early save");
  return send(request,...rest);
};
App.init = data => {
  try {
    check(!data.ladeFehler && !data.reloadRequired && !data.wartet && phase === undefined, "invalid open");
    if (data.gesperrt) {
      check(!dialog.locked && !data.daten, "locked response");
      init(data);
      check(gesperrt && !DATEN.muelltermine?.length && !laufenderSpeicher, "book exposed");
      dialog.locked = true;
      opened = data;
    } else {
      check(dialog.submitted === 1 && data.kennwort && data.daten, "unexpected book");
      const raw = JSON.parse(JSON.stringify(data));
      init(data);
      check(!gesperrt && kennwortAn && !document.getElementById("sperr-schleier") &&
        !document.getElementById("sperr-feld") && !sperrZustand.eingabe, "dialog not closed");
      dialog.closed = true;
      opened = raw;
    }
  } catch (e) { errors380.push("init " + e.message); }
};
const failedUnlock = App.entsperrtFehler.bind(App);
App.entsperrtFehler = data => { failedUnlock(data); errors380.push("native unlock rejected"); };
// Only operate the rendered dialog. The product alone builds and sends the unlock command.
window.enter380 = (route, value) => {
  try {
    const modal = document.querySelector('#sperr-schleier [role="dialog"][aria-modal="true"]');
    check(dialog.locked && gesperrt && !dialog.route && visible(modal) &&
      document.getElementById("schreibtisch").hasAttribute("inert"),"modal protection");
    const pad = modal.querySelector("#zahlenschloss");
    const field = modal.querySelector("#sperr-feld");
    const toggle = modal.querySelector("#sperr-umschalter");
    check(visible(pad) && !visible(field) && visible(toggle) && field.type === "password" &&
      pad.querySelectorAll("button").length === 12, "initial keypad");
    dialog.route = route;
    dialog.modal = true;
    if (route === "pin") {
      const press = key => {
        const button = pad.querySelector('[data-zeichen="'+key+'"]');
        check(visible(button) && !button.disabled, "unavailable button");
        button.click();
      };
      for (const digit of value) press(digit);
      check(modal.querySelectorAll(".sperr-punkt").length === value.length, "masked digits");
      press("ok");
    } else {
      check(route === "word","unknown mode");
      toggle.click();
      check(!visible(pad) && visible(field) && !field.disabled && field.type === "password" &&
        document.activeElement === field, "password input focus");
      for (const letter of value) {
        field.value += letter;
        field.dispatchEvent(new Event("input",{bubbles:true}));
      }
      check(field.value === value, "input");
      field.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",bubbles:true,cancelable:true}));
    }
    check(dialog.submitted === 1, "missing submit");
  } catch(e) { errors380.push("dialog " + e.message); }
};

window.tick380 = (diskHash, step, inputMode, plainHash) => {
  try {
    check(!errors380.length, errors380.join(" "));
    if (!opened) return null;
    if (opened.gesperrt) {
      check(!opened.daten && !opened.ladeFehler && phase === undefined, "locked book");
      opened = null;
      return {unlock:true};
    }
    if ((phase === undefined || pending) && !diskHash) return {inspect:true};
    if (phase === undefined) {
      startDisk = diskHash; startPlain = plainHash;
      check(opened.kennwort === true && startDisk !== startPlain, "encrypted book");
      phase = step; mode = inputMode; diskBefore = diskHash;
      check(Bruecke.vorhanden && !opened.gesperrt && opened.daten, "native profile");
      check(opened.daten.muelltermine.length === 20, "raw series count");
      for (const lang of locales) {
        const t = opened.daten.muelltermine.find(v => v.id === "fixture-" + lang);
        check(t && t.intervallTage === 7 && (states[phase].length ?
            same(t.muellAusnahmen, states[phase]) : !("muellAusnahmen" in t)), "raw exceptions");
      }
      check(dialog.closed && dialog.submitted === 1, "dialog incomplete");
      initialisiert = antwortErhalten = true;
      check(DATEN.syncEpoch === "fixture380" && DATEN.muelltermine.length === 20 &&
        DATEN.einstellungen.allgemein.kalenderAuswahl === (mode==="date"), "reopened settings");
      for (const lang of locales) verify(lang, phase, true).remove();
      if (phase < 4) edit();
    }
    if (pending) {
      const row = pending; pending = null;
      if (row.rejected) {
        check(diskHash === diskBefore && plainHash === startPlain, "rejected payload persisted");
        staleRejected = retry = true;
        DATEN.syncEpoch = "fixture380";
        speichereJetzt();
        return null;
      }
      check(plainHash === row.hash && diskHash !== plainHash && diskHash !== diskBefore &&
        same(JSON.parse(row.text).muelltermine, DATEN.muelltermine), "ACK/file disagreement");
      diskBefore = diskHash;
      receipts.push({lang: row.lang, id:row.id, hash:row.hash, cipher:diskHash});
      currentForm.remove();
      if (++pos < locales.length) edit();
    }
    if (phase !== 4 && pos !== 20) return null;
    check(!laufenderSpeicher && !speicherTimer && !errors380.length, "incomplete");
    return {pass:true, dialog, phase, mode, checked:20, receipts, staleRejected, startDisk, startPlain, diskHash};
  } catch (e) { return {pass:false, reason:String(e), stack:e.stack}; }
};
if (window.chrome?.webview) check(Bruecke.sende({cmd:"bereit"}), "open request");
