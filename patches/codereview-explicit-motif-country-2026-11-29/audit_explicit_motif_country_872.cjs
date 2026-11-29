/* #872 controlled source-host regression; not native DOM or package acceptance. Run from repository root after applying patch, or on original checkout for negative control. */
const fs=require("node:fs");
function take(src,name){const a=src.indexOf("  function "+name+"(");if(a<0)throw Error("missing "+name);const b=src.indexOf("\n  }\n",a);if(b<0)throw Error("end "+name);return src.slice(a,b+4)}
function audit(src,appearance){
 const results=[];function check(name,fn){try{if(fn()!==true)throw Error("not true");results.push({name,pass:true});}catch(e){results.push({name,pass:false,error:String(e)})}}
 function eq(a,b){return JSON.stringify(a)===JSON.stringify(b)}
 class Node {constructor(){this.children=[];this.dataset={};this.style={};this.classList={add(){}};}append(...xs){this.children.push(...xs);for(let x of xs)x.parent=this;}setAttribute(){}querySelectorAll(){return this.children.filter(x=>x.dataset.appearanceWatermark)}remove(){if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this)}}
 const doc={createElementNS:()=>new Node(),querySelector:()=>null,querySelectorAll:()=>[],body:{toggleAttribute(){}}};
 const win={};new Function("window","document",appearance)(win,doc);
 const a=src.indexOf("    const or = (e.ort");const b=src.indexOf("    const sch = ",a);if(a<0||b<0)throw Error("normalizer range");const norm=src.slice(a,b);
 const la=src.indexOf("  const LAENDER = [");const lb=src.indexOf("\n  ];",la);if(la<0||lb<0)throw Error("country table");const table=src.slice(la,lb+5);
 const extra=src.includes("  function motivOrtNachweis(")?take(src,"motivOrtNachweis")+"\n"+take(src,"bestaetigeMotivOrt"):"";
 const fac=new Function("window",`const msgid=x=>x, S=x=>x==null?"":String(x), N=x=>Number.isFinite(Number(x))&&Number(x)>0?Number(x):0;let prefix="", _=x=>prefix+x;
 ${table}
 ${take(src,"hatSchulferiengruppen")}
 ${take(src,"schulferienOhneRegion")}
 let DATEN,setupAbsichtenUebernommen=false,setupImportWarteschlange,setupSyncStarten,gesperrt=false,saves=0,draws=0,status=0;
 const Bruecke={vorhanden:false},planeSpeichern=()=>saves++,zeichneAlles=()=>draws++,ortStandAktualisieren=()=>status++,eigeneAnschriftTaugt=()=>true,starteNaechstenSetupImport=()=>{},setTimeout=()=>{},isoHeute=()=>"2027-07-14";
 ${extra}
 ${take(src,"aktualisiereErscheinungsbild")}
 ${take(src,"uebernehmeSetupAbsichten")}
 ${take(src,"wendeOrtAuswahlDatenAn")}
 function normalize(raw){const e={ort:raw},d={einstellungen:{ort:{}}};${norm}return d.einstellungen.ort;}
 function reset(raw={}){DATEN={einstellungen:{ort:normalize(raw),allgemein:{registerkarten:{},customTab:{},cloudSicherung:{},tray:{}},regional:{},adressen:{},sync:{},kalender:{}},customOrganizer:{modules:[]}};setupAbsichtenUebernommen=false;saves=draws=status=0;prefix="";gesperrt=false;}
 function setup(payload){setupAbsichtenUebernommen=false;return uebernehmeSetupAbsichten({setupAbsichten:payload})}
 return {reset,setup,select:wendeOrtAuswahlDatenAn,normalize,reopen(){DATEN.einstellungen.ort=normalize(JSON.parse(JSON.stringify(DATEN.einstellungen.ort)))},get(){return DATEN.einstellungen.ort},address(){return DATEN.einstellungen.adressen},lang(p){prefix=p},confirm(){if(typeof bestaetigeMotivOrt==="function"){bestaetigeMotivOrt();return true;}return false;},counters(){return {saves,draws,status}},lock(v){gesperrt=v},render:aktualisiereErscheinungsbild,countries:LAENDER};`);
 const f=fac(win);const pick=(date)=>{f.render(date);const n=new Node();win.MagnolieAppearance.day(n,date);return n.children[0]?.dataset.appearanceWatermark||"none"};
 const address=(country,state="")=>({addressChanged:true,address:{country,state,city:"Teststadt"}});
 const confirmed=(land,region="")=>({land,region,motivLand:land,motivRegion:region,alleRegionen:false,ferien:true,feiertage:true,abgerufen:123,jahre:[2027]});
 const cases={DE:["2027-10-03","unity-gate"],AT:["2027-10-26","neutrality-parliament"],CH:["2027-08-01","swiss-lantern"],LI:["2027-08-15","liechtenstein-lights"],LU:["2027-06-23","luxembourg-concert"],BE:["2027-07-21","belgian-banner"],NL:["2027-04-27","kings-crown"],FR:["2027-07-14","french-rosette"],IT:["2027-06-02","italian-ballot"],PL:["2027-11-11","polish-banner"],CZ:["2027-10-28","czech-proclamation"],ES:["2027-10-12","spanish-ribbon"]};
 for(const [land,[date,motif]] of Object.entries(cases)){
 check(land+" address only",()=>{f.reset();f.setup(address(land));return f.get().land===land&&pick(date)==="none"});
 check(land+" explicit selection",()=>{f.reset();f.setup(address(land==="DE"?"FR":"DE"));f.lang("other-language:");return f.select({land})&&pick(date)===motif&&f.address().landCode!==land});
 check(land+" save/normalize/reopen",()=>{f.reset();f.select({land});f.reopen();return pick(date)===motif});
 check(land+" unbound legacy",()=>{f.reset({land,abgerufen:123,jahre:[2027]});return pick(date)==="none"&&f.get().abgerufen===123});
 }
 check("FR address keeps provider country and sender",()=>{f.reset();f.setup(address("FR"));return f.get().land==="FR"&&f.address().landCode==="FR"&&f.address().absender.includes("Teststadt")});
 check("explicit region grants exact country and region",()=>{f.reset({land:"DE",region:"DE-SN"});return f.select({region:"DE-SN"})&&pick("2027-04-30")==="walpurgis-broom"});
 check("inferred Saxony has no regional motif",()=>{f.reset();f.setup(address("DE","Sachsen"));return f.get().region==="DE-SN"&&pick("2027-04-30")==="none"});
 check("country-only choice does not authorize regional motif",()=>{f.reset({land:"DE",region:"DE-SN"});return f.select({land:"DE"})&&pick("2027-04-30")==="none"&&pick("2027-10-03")==="unity-gate"});
 check("regional marker survives normalize",()=>{f.reset(confirmed("DE","DE-SN"));f.reopen();return pick("2027-04-30")==="walpurgis-broom"});
 check("mismatched region marker does not authorize",()=>{f.reset({...confirmed("DE","DE-SN"),region:"DE-BY"});return f.get().region==="DE-BY"&&pick("2027-04-30")==="none"&&pick("2027-10-03")==="unity-gate"});
 check("invalid region rejected atomically",()=>{f.reset(confirmed("DE","DE-SN"));const b=JSON.stringify(f.get());return f.select({land:"FR",region:"DE-SN"})===false&&JSON.stringify(f.get())===b});
 check("unknown country rejected atomically",()=>{f.reset(confirmed("DE","DE-SN"));const b=JSON.stringify(f.get());return f.select({land:"XX"})===false&&JSON.stringify(f.get())===b});
 check("clearing explicit country clears decorations",()=>{f.reset(confirmed("FR"));return f.select({land:""})&&pick("2027-07-14")==="none"});
 check("country changes invalidate stale region",()=>{f.reset(confirmed("DE","DE-SN"));return f.select({land:"FR"})&&f.get().region===""&&pick("2027-07-14")==="french-rosette"&&pick("2027-04-30")==="none"});
 check("implicit country change invalidates old choice",()=>{f.reset(confirmed("FR"));f.setup(address("DE"));return pick("2027-10-03")==="none"&&f.get().motivLand===""});
 check("implicit country roundtrip does not revive stale choice",()=>{f.reset(confirmed("FR"));f.setup(address("DE"));f.setup(address("FR"));return pick("2027-07-14")==="none"});
 check("same country address preserves valid explicit choice",()=>{f.reset(confirmed("FR"));f.setup(address("FR"));return pick("2027-07-14")==="french-rosette"});
 check("implicit region change invalidates old region",()=>{f.reset(confirmed("DE","DE-SN"));f.setup(address("DE","Bavaria"));return f.get().region==="DE-BY"&&f.get().motivRegion===""&&pick("2027-10-03")==="unity-gate"});
 check("implicit region roundtrip does not revive stale choice",()=>{f.reset(confirmed("DE","DE-SN"));f.setup(address("DE","Bavaria"));f.setup(address("DE","Sachsen"));return f.get().region==="DE-SN"&&pick("2027-04-30")==="none"});
 check("all-regions suppresses local motif",()=>{f.reset(confirmed("DE","DE-SN"));return f.select({alleRegionen:true})&&pick("2027-04-30")==="none"&&pick("2027-10-03")==="unity-gate"});
 check("disabling all-regions does not revive old local motif",()=>{f.reset(confirmed("DE","DE-SN"));f.select({alleRegionen:true});return f.select({alleRegionen:false})&&pick("2027-04-30")==="none"});
 check("visibility toggles do not confer confirmation",()=>{f.reset({land:"FR"});return f.select({feiertage:true,ferien:false})&&pick("2027-07-14")==="none"});
 check("known setup opt-in grants named school region",()=>{f.reset();f.setup({...address("FR"),schoolHolidays:true,schoolHolidayAreaExplicit:true,schoolHolidayRegion:"FR-ZC"});return f.get().ferien===true&&f.get().region==="FR-ZC"&&pick("2027-07-14")==="french-rosette"});
 check("setup opt-in without independent FR selection cannot authorize",()=>{f.reset();f.setup({...address("FR"),schoolHolidays:true,schoolHolidayRegion:"FR-ZC"});return f.get().ferien===false&&pick("2027-07-14")==="none"});
 check("foreign school region cannot authorize",()=>{f.reset();f.setup({...address("FR"),schoolHolidays:true,schoolHolidayAreaExplicit:true,schoolHolidayRegion:"DE-SN"});return f.get().ferien===false&&pick("2027-07-14")==="none"});
 check("setup skipped changes no scope",()=>{f.reset(confirmed("FR"));const b=JSON.stringify(f.get());f.setup({...address("DE"),setupSkipped:true});return JSON.stringify(f.get())===b&&pick("2027-07-14")==="french-rosette"});
 check("explicit same-country confirmation preserves provider settings",()=>{f.reset({land:"FR",region:"FR-ZC",alleRegionen:false,feiertage:false,ferien:true,setupFerienAbruf:true,abgerufen:123,jahre:[2027]});const before={...f.get()};const ok=f.confirm();const after={...f.get()};delete before.motivLand;delete before.motivRegion;delete after.motivLand;delete after.motivRegion;return ok&&eq(before,after)&&pick("2027-07-14")==="french-rosette"&&f.counters().saves===1&&f.counters().draws===1});
 check("confirmation button wired to helper",()=>src.includes('knopf(_("Apply") + " – " + _("Holiday watermark"), "", bestaetigeMotivOrt)')&&src.includes('motivWahl.id = "ort-motiv-bestaetigen";')&&src.includes("motivWahl.disabled = !landWahl.value;"));
 check("malformed country evidence rejected",()=>{f.reset({land:"FR",motivLand:true,motivRegion:"FR-ZC"});return pick("2027-07-14")==="none"});
 check("foreign evidence rejected",()=>{f.reset({land:"FR",motivLand:"DE",motivRegion:"FR-ZC"});return pick("2027-07-14")==="none"});
 check("locked context still hides motif",()=>{f.reset(confirmed("FR"));f.lock(true);const r=pick("2027-07-14");f.lock(false);return r==="none"});
 check("unsupported country never produces motif",()=>{f.reset({land:"XX",motivLand:"XX",region:"XX-1",motivRegion:"XX-1"});return pick("2027-07-14")==="none"});
 return {passed:results.filter(x=>x.pass).length,failed:results.filter(x=>!x.pass).length,results};
}
const paths=["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"];
let failed=0;for(const path of paths){const result=audit(fs.readFileSync(path,"utf8"),fs.readFileSync(path.replace("anwendung.js","appearance.js"),"utf8"));console.log(JSON.stringify({path,...result},null,2));failed+=result.failed;}process.exitCode=failed?1:0;
