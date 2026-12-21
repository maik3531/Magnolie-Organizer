"use strict";
const assert = require("node:assert/strict");
const probe = require("../../magnolie-organizer/pruefungen/orts-suche-dom.cjs");
function setup(w) {
  let rows = [], searches = 0;
  w.MagnoliePlaces = {hasDefaultPlace:true, search: async () => {searches++; return rows;}};
  return async ({t,q,init,option,input,enter,list,globe,tick}) => {
    await init();
    option().click();
    q("#einst-tab-allgemein").click();
    const layout=q("#allgemein-buchansicht");
    layout.value="compact";
    layout.dispatchEvent(new w.Event("change",{bubbles:true}));
    t.schliesseEinstellungen();
    const sheet=()=>q("#seiten").dataset.buchseite;
    assert.equal(sheet(),"links");
    globe().click();
    rows=[{name:"Museum Nord",meter:100},{name:"Museum Süd",meter:250}];
    input("Museum");enter();await tick();
    assert.equal(sheet(),"links");
    const selected=list().querySelectorAll(".zeilen-aktion")[1];
    list().scrollTop=21;
    selected.click();await tick();
    assert.equal(sheet(),"rechts");
    assert.ok(q("#ort-details").textContent.includes("Museum Süd"));
    assert.equal(w.document.activeElement,q("#kopf-rechts h2"));
    assert.equal(q("#seite-rechts").inert,false);
    q(".buch-seitenwechsel button").click();
    assert.equal(sheet(),"links");
    assert.equal(selected.getAttribute("aria-current"),"true");
    assert.equal(list().scrollTop,21);
    rows=[rows[0]];
    input("Museum Nord");enter();await tick();
    assert.equal(sheet(),"rechts");
    assert.ok(q("#ort-details").textContent.includes("Museum Nord"));
    assert.equal(w.document.activeElement,q("#kopf-rechts h2"));
    assert.equal(searches,2);
    q(".ort-details .ort-uebernahme button").click();await tick();
    assert.equal(sheet(),"rechts");
    assert.equal(q("#kontakt-firma").value,"Museum Nord");
    assert.equal(w.document.activeElement,q("#kontakt-firma"));
    assert.equal(t.daten().kontakte.length,1);

    // Browsing another result only covers the unsaved local form.
    const draft=q("#kontakt-firma");
    draft.value="Synthetic local draft";
    draft.dispatchEvent(new w.Event("input",{bubbles:true}));
    q(".buch-seitenwechsel button").click();
    globe().click();
    input("Museum Nord");enter();await tick();
    assert.equal(sheet(),"rechts");
    assert.equal(w.document.activeElement,q("#kopf-rechts h2"));
    assert.equal(q("#aenderungen-schleier"),null);
    assert.ok(draft.closest(".verborgen"));
    q(".buch-seitenwechsel button").click();
    globe().click();
    assert.equal(q("#kontakt-firma"),draft);
    assert.ok(!draft.closest(".verborgen"));
    assert.equal(draft.value,"Synthetic local draft");
    assert.equal(t.daten().kontakte.length,1);
  };
}
(async()=>{for(const root of ["../web","../../magnolie-organizer-windows/app/web"]){
  await probe(root,setup);console.log(root,"compact place detail, selection, scroll and draft OK");
}})().catch(e=>{console.error(e);process.exitCode=1;});
