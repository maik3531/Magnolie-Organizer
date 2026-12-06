"use strict";
// Executed in V8 against exact GitHub source content. Node invocation: node patches/open-issue-review-2026-12-05/566-bulk-page-probe.cjs [checkout-root] [--expect-old]
// Handler-level doubles, not an actual DOM, native application or persistence test.
function sections(s) {
 const base=s.indexOf("  function pruefeKontaktDateiImport("),end=s.indexOf("\n  function mergeKontakte(",base),fn=s.slice(base,end);
 const a=fn.indexOf('          wahl.addEventListener("change", () => {'),b=fn.indexOf('\n          zeile.open',a),c=fn.indexOf('      rest.addEventListener("change", () => {'),d=fn.indexOf('\n      knoepfe.append',c),h=fn.indexOf('      const uebertrageRestentscheidung = plan => {'),hEnd=h<0?-1:fn.indexOf('\n      const anwenden =',h);
 if([base,end,a,b,c,d].some(x=>x<0))throw Error("missing sections");
 return {base,end,fn,a,b,c,d,wahl:fn.slice(a,b),rest:fn.slice(c,d),helper:h<0?"":fn.slice(h,hEnd)};
}
function probe(s) {
 const x=sections(s);
 const setup=Function("plaene","state",`
 let entscheidungsVersion=0,hashesFertig=state.hashes;
 const providerIds=state.provider?plaene.map((_,i)=>"provider"+i):[];
 const kopie=x=>JSON.parse(JSON.stringify(x));
 const kanonischerEntwurf=x=>JSON.stringify(x);
 const BAUM_KONTAKT_LISTEN={ phones:{lesen:k=>k.phones||[]} };
 class Event{constructor(type){this.type=type;}}
 const rest={checked:false,addEventListener(type,fn){this.callback=fn}};
 const fields=plaene.map((p,i)=>({value:p.modus,dataset:{importEntscheidung:String(i)},addEventListener(type,fn){this.callback=fn},dispatchEvent(){this.callback()}}));
 const visible=i=>i>=state.page*25&&i<(state.page+1)*25;
 const zeilen={querySelector(q){let i=Number(q.match(/"(-?\\d+)"/)?.[1]);return visible(i)?fields[i]:null},querySelectorAll(){return fields.filter((f,i)=>visible(i))}};
 const zeichnen=()=>{state.draws++;};
 ${x.helper}
 for(let i=0;i<plaene.length;i++){const plan=plaene[i],wahl=fields[i];${x.wahl}}
 ${x.rest}
 return {choose(i,mode){if(!visible(i))throw Error("test chose hidden row");fields[i].value=mode;fields[i].dispatchEvent(new Event("change"))},check(v=true){rest.checked=v;rest.callback()},version(){return entscheidungsVersion}};
 `);
 const p=(o={})=>({modus:"",gewaehlt:false,eindeutig:true,neuereEntscheidung:"replace",zielId:"target",karte:{phones:["new"]},kandidaten:[{id:"target",phones:["existing"]}],auswahl:{felder:{name:"incoming"},listen:{}},...o});
 const results=[];
 function run(name,fn){try{fn();results.push({name,pass:true})}catch(e){results.push({name,pass:false,error:String(e.message||e)})}}
 const eq=(actual,expected)=>{if(JSON.stringify(actual)!==JSON.stringify(expected))throw Error(`expected ${JSON.stringify(expected)} got ${JSON.stringify(actual)}`)};
 function make(n=27,unique=true,hashes=true,provider=false){const plans=Array.from({length:n},()=>p({eindeutig:unique}));const state={page:0,draws:0,hashes,provider};return {plans,state,ui:setup(plans,state)}}
 run("new: checkbox after page change",()=>{const {plans,state,ui}=make(27,false);ui.choose(0,"new");state.page=1;ui.check();eq(plans.every(p=>p.modus==="new"),true);eq(state.page,1);eq(ui.version(),2)});
 run("replace: checkbox after page change",()=>{const {plans,state,ui}=make();ui.choose(0,"replace");state.page=1;ui.check();eq(plans.every(p=>p.modus==="replace"),true);eq(state.page,1)});
 run("merge: safe list defaults from hidden page",()=>{const {plans,state,ui}=make();plans[0].auswahl.listen={phones:{0:"add"}};ui.choose(0,"merge");state.page=1;ui.check();eq(plans[26].modus,"merge");eq(plans[26].auswahl.listen.phones,{0:"add"});eq(plans[26].auswahl.felder,{name:"incoming"})});
 run("new: checkbox first and across pages",()=>{const {plans,ui}=make(27,false);ui.check();ui.choose(0,"new");eq(plans.every(p=>p.modus==="new"),true)});
 run("new: checkbox after choice on same page",()=>{const {plans,ui}=make(2,false);ui.choose(0,"new");ui.check();eq(plans[1].modus,"new")});
 run("replace: ambiguous target stays unresolved",()=>{const {plans,ui}=make(2);plans[1].eindeutig=false;ui.check();ui.choose(0,"replace");eq(plans[1].modus,"")});
 run("merge: ambiguous source cannot propagate",()=>{const {plans,ui}=make(2,false);ui.check();ui.choose(0,"merge");eq(plans[1].modus,"")});
 run("new: explicit skip preserved",()=>{const {plans,ui}=make(3,false);ui.choose(1,"skip");ui.check();ui.choose(0,"new");eq(plans.map(p=>p.modus),["new","skip","new"])});
 run("newer: no reliable time keeps row unresolved",()=>{const {plans,ui}=make(3);plans[1].neuereEntscheidung=null;ui.check();ui.choose(0,"newer");eq(plans.map(p=>p.modus),["newer","","newer"])});
 run("hash wait prevents bulk",()=>{const {plans,ui}=make(2,true,false);ui.choose(0,"new");ui.check();eq(plans[1].modus,"")});
 run("uncheck does not propagate",()=>{const {plans,ui}=make(2);ui.choose(0,"replace");ui.check(false);eq(plans[1].modus,"")});
 run("no selection / only skip cannot seed checkbox",()=>{const {plans,ui}=make(2);ui.check();ui.check(false);ui.choose(0,"skip");ui.check();eq(plans[1].modus,"")});
 run("merge: heterogeneous list choices not copied",()=>{const {plans,ui}=make(2);plans[0].auswahl.listen={phones:{0:"add",1:"keep"}};ui.check();ui.choose(0,"merge");eq(plans[1].auswahl.listen,{})});
 run("provider automatic skip semantics retained",()=>{const {plans,ui}=make(2,true,true,true);plans[1].modus="skip";ui.check();ui.choose(0,"replace");eq(plans[1].modus,x.wahl.includes("providerIds.length")||x.helper.includes("providerIds.length")?"replace":"skip")});
 return results;
}
const fs=require("node:fs"),path=require("node:path");
const root=process.argv[2]||".";const old=process.argv.includes("--expect-old");let failed=false;
for(const p of ["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"]){const rs=probe(fs.readFileSync(path.join(root,p),"utf8"));console.log(JSON.stringify({path:p,results:rs},null,2));if(rs.filter(t=>!t.pass).length!==(old?3:0))failed=true;}
process.exitCode=failed?1:0;
