// #258: node audit_timezone_dialog_258.cjs magnolie-organizer/web/anwendung.js magnolie-organizer-windows/app/web/anwendung.js
async function audit(source){
 class Node {
  constructor(tag,label=""){this.tag=tag;this.children=[];this.parent=null;this.id="";this.value="";this.checked=false;this.disabled=false;this.open=false;this.events={};this.dataset={};this.attrs={};this.textContent=label;}
  append(...xs){for(const x of xs){if(x instanceof Node){x.parent=this;this.children.push(x)}else this.append(new Node("#text",String(x)))}}
  replaceChildren(...xs){for(const x of this.children)x.parent=null;this.children=[];this.append(...xs)}
  remove(){if(this.parent){this.parent.children=this.parent.children.filter(x=>x!==this);this.parent=null}}
  get isConnected(){return this.tag==="body"||!!this.parent?.isConnected}
  get options(){return this.children.filter(n=>n.tag==="option")}
  setAttribute(k,v){this.attrs[k]=v}
  addEventListener(k,v){(this.events[k]??=[]).push(v)}
  async trigger(k){for(const fn of this.events[k]??[])await fn()}
 }
 function find(root,pred){if(pred(root))return root;for(const c of root.children){const n=find(c,pred);if(n)return n}return null}
 function visible(n){if(!n||!n.isConnected)return false;for(let p=n.parent;p;p=p.parent)if(p.tag==="details"&&!p.open&&n.tag!=="summary")return false;return true}
 const result={}; const check=(name,value)=>{result[name]=!!value};
 async function host(mode="automatic",sourceSetting="phone"){
  const body=new Node("body"),calls=[],messages=[];
  const saved={time_zone_management:mode,time_zone_detection:sourceSetting,time_zone_manual:"Europe/Berlin",time_zone:"Europe/Berlin",time_zone_detected_source:"system",time_zone_detected_at_ms:0,appointment_time_zone_display:"own",task_time_zone_display:"own"};
  const state={settings:saved,revision:"r1",time_zone_management_supported:true,time_zone_detection_available:true};
  const el=(tag,_class,label)=>new Node(tag,label??"");
  const field=(opts,value)=>{let n=new Node("select");for(const [id,label] of opts){let opt=new Node("option",label);opt.value=id;n.append(opt)}n.value=value;return n};
  const env={zeitzonenDialogLaedt:false,zeitzonenAktionLaeuft:false,Bruecke:{vorhanden:true},DATEN:{kontakte:[],termine:[{id:"t",titel:"Appointment",zeit:"12:00"}],aufgaben:[],einstellungen:{regional:{timeZoneManagement:mode}}},gesperrt:false,navigiereMitGuard:action=>action(),pruefeZeitzonenDialogStart:()=>{},
  AbortController:class{constructor(){this.signal={aborted:false}}abort(){this.signal.aborted=true}},
  mcpRegionaleEinstellungenWerkzeuge:()=>[{call:async()=>{calls.push(["read"]);return state}},{call:async p=>{calls.push(["save",JSON.parse(JSON.stringify(p))]);return {}}}],
  mcpZeitzonenWerkzeuge:()=>[{call:async p=>{calls.push(["detect",p]);return {time_zone:"UTC",source:"system"}}},{call:async p=>{calls.push(["apply",p]);return {}}}],
  mcpKontaktWerkzeuge:()=>[],mitGeschlossenenEinstellungen:async fn=>fn(),el,eingabe:(tag,value)=>{let n=new Node("input");n.type=tag;n.value=value;return n},auswahlFeld:field,formZeile:(label,n)=>{let row=new Node("row",label);row.append(n);return row},knopf:(label,_class,fn)=>{let b=new Node("button",label);b.addEventListener("click",fn);return b},document:{body,createTextNode:t=>new Node("#text",t),createElement:t=>new Node(t)},_:v=>v,zeitzonenName:v=>v,datumText:()=>"",kanonischerText:v=>v.toLowerCase(),zeitzonenAuswahl:(value,system,empty)=>field([...(empty?[["",""]]:[]),...(system?[["system","System"]]:[]),["UTC","UTC"],["Europe/Berlin","Berlin"],["America/New_York","New York"]],value),beendeModal:()=>{},registriereModal:()=>{},zettel:v=>messages.push(v),kontaktName:v=>v.id,oeffneEintragsZeitzone:()=>{}};
  await new Function("env","with(env){return ("+source+")();}")(env);
  const get=id=>find(body,n=>n.id===id);
  const change=async(id,value)=>{let n=get(id);if(!n)throw Error("missing "+id);n.value=value;await n.trigger("change")};
  return {body,get,change,calls,messages};
 }
 let h=await host(),advanced=h.get("zeitzonen-erweitert");
 check("dialog_opened",!!h.get("zeitzonenverwaltung"));
 check("no_write_on_open",h.calls.length===1&&h.calls[0][0]==="read");
 check("advanced_native_details_closed",advanced?.tag==="details"&&advanced.open===false);
 check("master_visible",visible(h.get("zeitzonen-aktiv")));
 check("mode_visible",visible(h.get("zeitzonen-modus")));
 check("advanced_scope_hidden_initially",!visible(h.get("zeitzonen-bereich")));
 check("automatic_source_hidden_initially",!visible(h.get("zeitzonen-quelle")));
 check("automatic_fallback_hidden_initially",!visible(h.get("zeitzonen-manuell")));
 check("automatic_detect_hidden_initially",!visible(h.get("zeitzonen-erkennen")));
 if(advanced)advanced.open=true;
 check("advanced_controls_reachable",visible(h.get("zeitzonen-bereich"))&&visible(h.get("zeitzonen-quelle"))&&visible(h.get("zeitzonen-manuell"))&&visible(h.get("zeitzonen-erkennen")));
 check("existing_source_preserved",h.get("zeitzonen-quelle")?.value==="phone");
 check("existing_fallback_preserved",h.get("zeitzonen-manuell")?.value==="Europe/Berlin");
 await h.change("zeitzonen-quelle","system");await h.change("zeitzonen-manuell","America/New_York");
 check("advanced_stays_open_after_redraw",!advanced||advanced.open===true);
 await h.change("zeitzonen-bereich","calendar");
 check("calendar_policy_reachable",visible(h.get("zeitzonen-kalender")));
 check("normal_mode_remains_visible_in_other_scope",visible(h.get("zeitzonen-modus")));
 await h.change("zeitzonen-kalender","source");await h.change("zeitzonen-bereich","tasks");await h.change("zeitzonen-aufgaben","contact");await h.change("zeitzonen-bereich","own");
 check("draft_survives_scope_navigation",h.get("zeitzonen-quelle")?.value==="system"&&h.get("zeitzonen-manuell")?.value==="America/New_York");
 if(advanced)advanced.open=false;
 check("collapse_hides_source_again",!visible(h.get("zeitzonen-quelle")));
 await h.get("zeitzonen-speichern").trigger("click");
 const save=h.calls.find(c=>c[0]==="save")?.[1];
 check("save_keeps_exact_contract",JSON.stringify(save)===JSON.stringify({expected_revision:"r1",time_zone_management:"automatic",time_zone_detection:"system",time_zone_manual:"America/New_York",appointment_time_zone_display:"source",task_time_zone_display:"contact"}));
 check("automatic_apply_still_called_once",h.calls.filter(c=>c[0]==="apply").length===1);
 check("no_detect_during_navigation",h.calls.every(c=>c[0]!=="detect"));
 h=await host("manual");advanced=h.get("zeitzonen-erweitert");
 check("manual_zone_visible_without_advanced",visible(h.get("zeitzonen-manuell")));
 check("manual_mode_preserved",h.get("zeitzonen-modus")?.value==="manual");
 await h.change("zeitzonen-manuell","UTC");await h.get("zeitzonen-speichern").trigger("click");
 check("manual_saved_without_automatic_apply",h.calls.find(c=>c[0]==="save")?.[1].time_zone_manual==="UTC"&&h.calls.every(c=>c[0]!=="apply"));
 h=await host("off");
 check("off_state_preserved",!h.get("zeitzonen-aktiv").checked&&h.get("zeitzonen-modus").disabled&&h.get("zeitzonen-manuell").disabled);
 await h.get("zeitzonen-speichern").trigger("click");
 check("off_save_unchanged",h.calls.find(c=>c[0]==="save")?.[1].time_zone_management==="off"&&h.calls.every(c=>c[0]!=="apply"));
 return {checks:result,passed:Object.values(result).filter(Boolean).length,total:Object.keys(result).length};
}
(async()=>{const fs=require("node:fs");let all=[];for(const path of process.argv.slice(2)){const s=fs.readFileSync(path,"utf8");const start=s.indexOf("  function oeffneZeitzonenManagement()"),end=s.indexOf("  function oeffneEintragsZeitzone(",start);if(start<0||end<0)throw Error("missing source function");all.push({path,...await audit(s.slice(start,end))});}if(!all.length)throw Error("supply product paths");console.log(JSON.stringify(all,null,2));process.exitCode=all.some(r=>r.passed!==r.total)?1:0;})().catch(e=>{console.error(e);process.exitCode=2});
