// #1408 – Run from repository root: node patches/open-issue-review-2026-12-05/1408-calendar-selection-20261227.cjs
// Tests the actual working-tree functions. Unpatched source exits 1; patched source must exit 0.
const fs = require("node:fs");
const path = require("node:path");
function probe(source) {
 const extract=(a)=>{let i=source.indexOf("  function "+a+"(");let j=source.indexOf("\n  }\n",i);if(i<0||j<0)throw Error(a);return source.slice(i,j+5)};
 const funcs=extract("wendeSyncEinstellungenDatenAn")+"\n"+extract("fuelleEdsAuswahl");
 const cases=[
 ["add while existing source absent",["A"],"A",["B"],[["B",true]],["A","B"],"A",1],
 ["uncheck visible source while other absent",["A","B"],"A",["B"],[["B",false]],["A"],"A",1],
 ["add with reverse listing order",["A"],"A",["B","A"],[["B",true]],["A","B"],"A",1],
 ["remove primary, retain other",["A","B"],"A",["A","B"],[["A",false]],["B"],"B",1],
 ["explicitly clear last visible source",["A"],"A",["A"],[["A",false]],[],"",1],
 ["first selection",[],"",["B"],[["B",true]],["B"],"B",1],
 ["no action leaves missing binding untouched",["A"],"A",["B"],[],["A"],"A",0],
 ["two toggles preserve offline source",["A"],"A",["B","C"],[["B",true],["C",true],["B",false]],["A","C"],"A",3],
 ["missing primary stays primary when adding",["A","B"],"B",["A","C"],[["C",true]],["A","B","C"],"B",1],
 ["reselect after reconnection",["A","B"],"A",["A","B"],[["A",false],["A",true]],["B","A"],"B",2],
 ["explicit idempotent selection",["A","B"],"A",["B"],[["B",true]],["A","B"],"A",1],
 ["all sources absent no action",["A"],"A",[],[],["A"],"A",0]
 ];
 const results=[];
 for(const [name,initial,primary,visible,actions,expected,expectedPrimary,count] of cases){
   const make=(tag)=>({tag,children:[],dataset:{},checked:false,append(...x){this.children.push(...x)},addEventListener(k,f){this.handler=f},querySelector(){return null},querySelectorAll(sel){const out=[];function visit(n){if(!n||typeof n!=="object")return;if(n.tag==="input"&&n.checked)out.push(n);for(const x of n.children||[])visit(x)}visit(this);return out}});
   const els={"#sync-status":make("status"),"#sync-wahl":make("wahl"),"#sync-jetzt":make("button")};
   let writes=0;const DATEN={einstellungen:{sync:{kalenderUids:[...initial],kalenderUid:primary,adressbuchUid:"unchanged"}}};
   const document={createElement:make,createTextNode:s=>s};
   const run=new Function("DATEN","$","el","document","_","baueKontaktAbgleich","syncLaeuft","zeitZeileLetzterSync","planeSpeichern","uebersetzt",funcs+"\nreturn fuelleEdsAuswahl;");
   run(DATEN,k=>els[k],make,document,x=>x,()=>null,false,()=>"",()=>writes++,()=> "")({verfuegbar:true,kalender:visible.map(uid=>({uid,name:uid})),adressbuecher:[]});
   const all=[];function visit(n){if(!n||typeof n!=="object")return;if(n.tag==="input")all.push(n);for(const x of n.children||[])visit(x)}visit(els["#sync-wahl"]);
   for(const [id,checked] of actions){const n=all.find(x=>x.value===id);if(!n)throw Error("missing "+id);n.checked=checked;n.handler()}
   const s=DATEN.einstellungen.sync;
   results.push({name,pass:JSON.stringify(s.kalenderUids)===JSON.stringify(expected)&&s.kalenderUid===expectedPrimary&&s.adressbuchUid==="unchanged"&&writes===count,actual:s.kalenderUids,primary:s.kalenderUid,writes,expected,expectedPrimary});
 }
 return results;
}
const root = process.argv[2] || process.cwd();
const paths = ["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"];
const result = paths.map(p => ({path:p, cases:probe(fs.readFileSync(path.join(root,p),"utf8"))}));
console.log(JSON.stringify(result,null,2));
if(result.some(r=>r.cases.some(c=>!c.pass))) process.exitCode=1;
