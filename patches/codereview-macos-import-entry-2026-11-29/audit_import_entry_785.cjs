async function audit(source, recipe, device, candidate) {
  const start=source.indexOf("  function baueSeiteImport(wurzel) {");
  const end=source.indexOf("  function baueSeiteExport(wurzel) {",start);
  if(start<0||end<0)throw Error("missing canonical function");
  let fn=source.slice(start,end).trimEnd();
  if(candidate) {
    const block=recipe.split("# BEGIN MAC_IMPORT_ENTRY_785")[1].split("# END MAC_IMPORT_ENTRY_785")[0];
    const m=[...block.matchAll(/text = replace_once\(text, '''([\s\S]*?)''',\s*'''([\s\S]*?)'''\)/g)];
    if(m.length!==1||source.split(m[0][1]).length!==2||fn!==m[0][1])throw Error("projection anchor");
    fn=m[0][2];
  }
  const host=new Function("candidate", device+"\n"+fn+"\n"+String.raw`
    const calls=[], saves=[], notices=[], pages=[];
    const book={untouched:true};
    let DATEN=book, blocked=false, draft=false, competing=false, allowed=true;
    const modalStapel=[];
    const settings={classList:{contains:()=>false}};
    const window={MacBeta:{text:x=>x}};
    const _=x=>x;
    const node=(tag,text="",click=null)=>({tag,text,children:[],dataset:{},disabled:false,id:"",
      append(...xs){this.children.push(...xs)}, click(){if(!this.disabled)click?.()}, rawClick(){click?.()}});
    const flatten=n=>[n,...(n.children||[]).flatMap(flatten)];
    const document={querySelectorAll:selector=>pages.filter(x=>selector.includes("#"+x.id)).flatMap(flatten).filter(n=>n.dataset?.macosDeviceImport)};
    const el=(tag,cls,text)=>node(tag,text), abschnitt=(title,desc)=>{let n=node("section",title);n.append(node("p",desc));return n};
    const knopf=(title,cls,fn)=>node("button",title,fn);
    const registerAktiv=()=>allowed;
    const Bruecke={vorhanden:true,sende:x=>{calls.push(x);return true}};
    const starteImport=(art,nurKontakte=false,quelle="")=>calls.push({cmd:art==="lokal"?"import_lokal":"import",art,quelle});
    const macOSBetaStartNoteImport=()=>calls.push({cmd:"notiz_dateien_importieren"});
    const macOSBetaStartCalendarImport=()=>calls.push({cmd:"macos_kalender_importieren"});
    const macOSBetaStartContactImport=()=>calls.push({cmd:"macos_kontakte_importieren"});
    const macOSBetaStartReminderImport=()=>calls.push({cmd:"macos_erinnerungen_importieren"});
    const macOSBetaStartAppleNotesImport=()=>calls.push({cmd:"macos_apple_notizen_importieren"});
    const macOSBetaCalendarImportBlocked=()=>blocked;
    const macOSBetaCalendarImportHasSettingsDraft=()=>draft;
    const zettel=x=>notices.push(x);
    const navigiereMitGuard=fn=>{fn();return Promise.resolve()};
    const nachDauerhaftemSpeichern=(ok,bad)=>saves.push({ok,bad});
    const $=()=>settings, schliesseEinstellungen=()=>{};
    const page=(which="import")=>{const root=node("div");root.id="einst-seite-"+which;pages.push(root);
      (which==="import"?baueSeiteImport:macOSBetaDeviceImportPage)(root);return root};
    const buttons=p=>flatten(p).filter(n=>n.tag==="button");
    const texts=p=>flatten(p).map(n=>n.text).filter(Boolean);
    return {page,buttons,texts,calls,saves,notices, book, mutate:()=>{DATEN={other:true}}, block:()=>{blocked=true}, draft:()=>{draft=true}, noContacts:()=>{allowed=false}, lateModal:()=>modalStapel.push({schleier:{isConnected:true}})};
`)(candidate);
  const results=[];
  const test=(name,pass)=>results.push({name,pass:!!pass});
  const copyIDs=["calendar","contact","reminder","apple-notes"].map(x=>"macos-import-"+x+"-copy");
  const deviceIDs=["macos-device-note-files","macos-device-calendar-file",...copyIDs.map(x=>x.replace("macos-import","macos-device"))];
  const typed=["macos_kalender_importieren","macos_kontakte_importieren","macos_erinnerungen_importieren","macos_apple_notizen_importieren"];
  const b=host.buttons(host.page()), dev=host.buttons(host.page("baum"));
  const archive=b.find(x=>x.id==="gesamtarchiv-import");
  test("archive disabled",archive?.disabled===true);
  test("archive limitation explicit",archive?.text?.includes("Unavailable"));
  archive?.rawClick();test("archive cannot dispatch unsupported command",!host.calls.some(x=>x.cmd==="gesamtarchiv_waehlen"));host.calls.length=0;
  test("no unsupported desktop discovery",!b.some(x=>/^(Evolution|Thunderbird)$|Magnolie Notes \/ Android/.test(x.text)));
  test("existing five classical file controls",["Calendar file","Lotus Organizer","Claws Mail XML","vCard","LDIF address"].every(x=>b.some(y=>y.text.startsWith(x))));
  test("existing device page IDs intact",JSON.stringify(dev.map(x=>x.id))===JSON.stringify(deviceIDs));
  test("four native copies visible",copyIDs.every(id=>b.some(x=>x.id===id)));
  test("render is side effect free",host.calls.length===0&&host.saves.length===0&&host.book.untouched);
  for(const id of copyIDs) {
    const n=b.find(x=>x.id===id);
    if(!n){for(const name of ["waits for save","pending disables both pages","exact dispatch","release controls","no second dispatch"])test(id+" "+name,false);continue}
    n.click();n.rawClick();dev.at(-1).rawClick();await Promise.resolve();await Promise.resolve();
    test(id+" waits for save",host.saves.length===1&&host.calls.length===0);
    test(id+" pending disables both pages",[...b,...dev].filter(x=>x.dataset.macosDeviceImport).every(x=>x.disabled));
    host.saves.shift()?.ok();
    test(id+" exact dispatch",JSON.stringify(host.calls)===JSON.stringify([{cmd:typed[copyIDs.indexOf(id)]}]));
    test(id+" release controls",[...b,...dev].filter(x=>x.dataset.macosDeviceImport).every(x=>!x.disabled));
    test(id+" no second dispatch",host.calls.length===1&&host.saves.length===0);host.calls.length=0;
  }
  const fail=b.find(x=>x.id===copyIDs[0]);if(fail){fail.click();await Promise.resolve();await Promise.resolve();host.saves.shift()?.bad(Error("Save failed"));test("NACK no native action",host.calls.length===0&&host.notices.includes("Save failed")&&!fail.disabled);
    fail.click();await Promise.resolve();await Promise.resolve();host.mutate();host.saves.shift()?.ok();test("book replacement blocks start",host.calls.length===0&&!fail.disabled);
    host.draft();fail.click();await Promise.resolve();test("settings draft prevents start",host.calls.length===0&&host.saves.length===0);
  } else {test("NACK no native action",false);test("book replacement blocks start",false);test("settings draft prevents start",false);}
  host.noContacts();const hidden=host.buttons(host.page());test("disabled address register preserves classical contact-file gating",!hidden.some(x=>/Claws Mail XML|vCard|LDIF address/.test(x.text)));
  test("book not changed by rendering/selection",host.book.untouched===true);
  return {passed:results.filter(x=>x.pass).length,total:results.length,results};
}

if (require.main === module) { const fs = require("node:fs"); const [source,recipe,device,mode]=process.argv.slice(2); audit(fs.readFileSync(source,"utf8"),fs.readFileSync(recipe,"utf8"),fs.readFileSync(device,"utf8"),mode==="candidate").then(x=>{console.log(JSON.stringify(x,null,2));if(x.passed!==x.total)process.exitCode=1;}).catch(e=>{console.error(e);process.exitCode=2;}); }
