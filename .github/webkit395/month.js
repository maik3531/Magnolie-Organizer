"use strict";
void (async () => {
  const send = text => window.webkit.messageHandlers.result395.postMessage(text);
  const check = (ok, msg) => { if (!ok) throw Error(msg); };
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const frame = () => new Promise(resolve => requestAnimationFrame(() => resolve(performance.now())));
  const all = [0,1];
  const kontakte = Array.from({length:count395}, (_,i) => ({
    id:"c"+i, vorname:"Synthetic", nachname:"Person"+i,
    vcardRoundtrip:["CATEGORIES:"+(i%2 ? "Colleagues" : "Patients")]
  }));
  kontakte[0].kontaktAliase = {ids:["first-alias"]};
  const data = {kontakte, termine:[], jahrestage:[]};
  for (const [i,kontaktId] of [[0,"first-alias"],[1,"c1"]]) {
    data.termine.push({id:"event"+i,kontaktId,titel:"Appointment"+i,datum:"2032-05-04",zeit:`0${8+i}:00`});
    data.jahrestage.push({id:"mark"+i,kontaktId,name:"Mark"+i,datum:"1990-05-05",typ:"birthday"});
  }
  App.init({daten:data,neu:false,handbuchInstalliert:true,regional:{language:"en",timeZone:"UTC"}});
  const book = OrganizerTest.daten(), state = OrganizerTest.zustand();
  const policy = book.einstellungen.adressen.gruppenAusschluss;
  check(book.kontakte.length === count395, "size");
  document.querySelector("#deckel").click();
  await wait(1600);
  check(document.querySelector("#deckel.weg"), "cover");
  state.sektion = "kalender";
  Object.assign(state.kalender,{ansicht:"month",jahr:2032,monat:4,tag:"2032-05-01",
    uebersichtAb:null,bearbeiteId:null});
  const snapshot = () => JSON.stringify([book.kontakte,book.termine,book.jahrestage,
    book.einstellungen.adressen.gruppenAusschluss]);
  function visible(el) {
    const r = el.getBoundingClientRect();
    const hit = document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
    // Stars are pointer-events:none; their day header receives the hit.
    const target = el.matches(".jt-stern") ? el.parentElement : el;
    check(r.width>0 && r.height>0 && hit && target.contains(hit), "covered: "+el.className);
    for (let p=el;p;p=p.parentElement) {
      const css = getComputedStyle(p);
      check(css.visibility==="visible" && Number(css.opacity)>0, "hidden: "+el.className);
    }
    return el;
  }
  const nodes = s => [...document.querySelectorAll(s)].map(visible);
  async function render(label, grid, list) {
    const before = snapshot();
    await frame();
    const tick = wait(0).then(() => performance.now());
    const start = performance.now();
    window.draw395();
    const end = performance.now();
    const next = await frame(), second = await frame(), timer = await tick;
    check(document.querySelectorAll(".monatsraster .kal-tag").length===42, label+" month");
    const ids = nodes(".monatsraster .mini-termin").map(el => {
      check(el.textContent.includes("Appointment"+el.dataset.terminId.slice(5)), "grid title");
      return el.dataset.terminId;
    }).sort();
    const titles = nodes(".termin-uebersicht .ue-titel").map(el => el.textContent).sort();
    const stars = nodes(".monatsraster .jt-stern").flatMap(el => el.title.split(", ")).sort();
    const marks = nodes(".termin-uebersicht .ue-jahrestag").map(el =>
      /^✱ (Mark[01]) – /.exec(el.textContent)?.[1]).sort();
    for (const [actual,expected,prefix] of [[ids,grid,"event"],[titles,list,"Appointment"],
        [stars,grid,"Mark"],[marks,list,"Mark"]]) {
      check(JSON.stringify(actual)===JSON.stringify(expected.map(i => prefix+i)),
        label+" "+prefix+" "+JSON.stringify(actual));
    }
    check(!window.save395 && snapshot()===before && OrganizerTest.daten()===book, label+" mutation/save");
    send(JSON.stringify({label,ids,titles,stars,marks,saves:window.save395,
      sync_ms:end-start,timer_ms:timer-start,raf1_ms:next-start,raf2_ms:second-start}));
  }
  policy.enabled=false;
  await render("disabled",all,all);
  policy.enabled=true;
  Object.assign(policy.overview,{groups:["Patients"],calendar:true,scope:"all"});
  await render("patients",[1],[1]);
  policy.overview.groups=["Colleagues"];
  await render("changed-policy",[0],[0]);
  policy.overview.calendar=false;
  await render("overview-only",all,[0]);
  book.kontakte.find(c => c.id==="c1").vcardRoundtrip=["CATEGORIES:Patients"];
  await render("changed-contact",all,all);
  policy.enabled=false;
  await render("disabled-again",all,all);
  await wait(2700);
  check(window.save395===0,"late save");
  send("done");
})().catch(err => window.webkit.messageHandlers.result395.postMessage(String(err)));
