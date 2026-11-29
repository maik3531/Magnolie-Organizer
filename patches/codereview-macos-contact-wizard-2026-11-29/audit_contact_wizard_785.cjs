// Node.js: node audit_contact_wizard_785.cjs canonical.js project_ui.py system-contact-import.js
const fs=require("node:fs");
function run(source,native){
 const wizard=source.slice(source.indexOf("  function kontaktAssistentAbschliessen("),source.indexOf("\n  function oeffneHandbuch()"));
 const starter=native.slice(native.indexOf("  function macOSBetaStartContactImport()"),native.indexOf("  function macOSBetaContactObject"));
 function host(options={}){
  const state={messages:[],imports:[],saved:[],notices:[],opened:[],blocked:false,draft:false};
  function node(tag,cls="",txt=""){const n={tag,cls,children:[],disabled:false,isConnected:true,append(...xs){this.children.push(...xs)},setAttribute(){},focus(){},remove(){this.isConnected=false},querySelectorAll(q){return this.children.flatMap(x=>[((q==="button"&&x.tag==="button")||(q===".einst-hinweis"&&x.cls==="einst-hinweis"))?x:null,...x.querySelectorAll(q)]).filter(Boolean)},querySelector(q){return this.querySelectorAll(q)[0]||null}};Object.defineProperty(n,"textContent",{get(){return this._txt},set(v){this._txt=v;this.children=[]}});n.textContent=txt||"";return n}
  return Function("env",`const {state,node,options}=env;const _=x=>x,el=node,document={body:node("body")},window={MacBeta:{text:x=>x}};
  const knopf=(label,cls,action)=>{const b=node("button",cls,label);b.action=action;return b;};
  let kontaktAssistentAusstehend=options.pending!==false,kontaktAssistentSchleier=null,kontaktAssistentQuellenSeite=null,handbuchHinweisAusstehend=!!options.handbook;
  let letzterEdsStatus={alleAdressbuecher:[{uid:"native-test",art:"macos",name:"Contacts"}]};
  let einstSeite="",macOSBetaContactProposal=null,modalStapel=[];
  const DATEN={einstellungen:{allgemein:{kontaktErsteinrichtungVersion:0},sync:{adressbuchUid:"keep",beimStart:false}}};
  const Bruecke={vorhanden:true,sende:m=>{state.messages.push(m.cmd);return true}};
  const starteImport=(...a)=>state.imports.push(a),starteSync=x=>state.opened.push("sync-run"),oeffneEinstellungen=()=>state.opened.push(einstSeite);
  const nachDauerhaftemSpeichern=(ok,fail)=>state.saved.push({ok,fail}),beendeModal=()=>{},registriereModal=(s,d,o)=>{state.modal=o};
  const macOSBetaContactBlocked=()=>state.blocked,macOSBetaContactDiscardObsoleteReview=()=>{},macOSBetaContactHasSettingsDraft=()=>state.draft,macOSBetaContactTr=x=>x;
  const navigiereMitGuard=fn=>fn(),$=()=>({classList:{contains:()=>true}}),schliesseEinstellungen=()=>{},zettel=x=>state.notices.push(x);
  `+wizard+"\n"+starter+`
  return {show:zeigeKontaktAssistent,state,get buttons(){return kontaktAssistentSchleier?.querySelectorAll("button")||[]},get setup(){return DATEN.einstellungen.allgemein.kontaktErsteinrichtungVersion},get sync(){return DATEN.einstellungen.sync},get pending(){return kontaktAssistentAusstehend},
  click(label){const b=this.buttons.find(x=>x.textContent===label);if(!b||b.disabled)return false;b.action();return true;},ack(){state.saved.shift()?.ok();},nack(){const p=state.saved.shift();if(p?.fail)p.fail(Error("NACK"));else kontaktAssistentSpeicherFehler("NACK");},close(){state.modal.schliessen()}};`)({state,node,options});
 }
 const checks=[],test=(name,fn)=>{try{checks.push({name,pass:!!fn()})}catch(e){checks.push({name,pass:false,error:String(e)})}},apple="Copy macOS contacts",vcf="vCard file (.vcf), including iPhone/iCloud export …";
 test("initial wizard opens",()=>host().show()===true);
 test("handbook pending prevents wizard",()=>host({handbook:true}).show()===false);
 test("not pending prevents wizard",()=>host({pending:false}).show()===false);
 test("only implemented one-time options",()=>{const h=host();h.show();return h.buttons.some(b=>b.textContent===apple)&&h.buttons.some(b=>b.textContent===vcf)&&!h.buttons.some(b=>["Evolution","Thunderbird"].includes(b.textContent))});
 test("no redundant wizard EDS discovery",()=>{const h=host();h.show();return !h.state.messages.includes("eds_status")});
 test("Apple copy waits for setup SaveACK then native guard SaveACK",()=>{const h=host();h.show();if(!h.click(apple))return false;const a=h.state.messages.length===0;h.ack();const b=h.state.messages.length===0&&!h.pending;h.ack();return a&&b&&h.state.messages.join(",")==="macos_kontakte_importieren"});
 test("Apple copy NACK does not call native; retry possible",()=>{const h=host();h.show();if(!h.click(apple))return false;h.nack();const a=h.setup===0&&h.pending&&h.state.messages.length===0;h.click(apple);h.ack();h.ack();return a&&h.state.messages.join(",")==="macos_kontakte_importieren"});
 test("native blocked after setup ACK prevents picker",()=>{const h=host();h.show();if(!h.click(apple))return false;h.state.blocked=true;h.ack();return h.state.messages.length===0&&h.state.saved.length===0});
 test("native second SaveACK NACK prevents picker",()=>{const h=host();h.show();if(!h.click(apple))return false;h.ack();h.nack();return h.state.messages.length===0&&h.state.notices.includes("NACK")});
 test("native account draft prevents picker",()=>{const h=host();h.show();if(!h.click(apple))return false;h.state.draft=true;h.ack();return h.state.messages.length===0&&h.state.notices.length===1});
 test("vCard path stays behind setup SaveACK",()=>{const h=host();h.show();if(!h.click(vcf))return false;const a=h.state.imports.length===0;h.ack();return a&&JSON.stringify(h.state.imports)==='[["vcf"]]'});
 test("Synchronization opens settings only, no implicit source or auto permission",()=>{const h=host();h.show();if(!h.click("Synchronization"))return false;const a=h.state.opened.length===0;h.ack();return a&&h.state.opened.join(",")==="sync"&&JSON.stringify(h.sync)==='{"adressbuchUid":"keep","beimStart":false}'});
 test("Synchronization NACK never opens settings",()=>{const h=host();h.show();if(!h.click("Synchronization"))return false;h.nack();return h.state.opened.length===0&&h.pending&&h.setup===0});
 test("Not now does not import or change sync",()=>{const h=host();h.show();h.click("Not now");h.ack();return !h.pending&&h.setup===1&&!h.state.imports.length&&!h.state.opened.length&&h.sync.adressbuchUid==="keep"&&!h.sync.beimStart});
 test("double click cannot enqueue duplicate save",()=>{const h=host();h.show();if(!h.click(apple))return false;return !h.click(apple)&&h.state.saved.length===1});
 test("closing wizard uses existing skip path",()=>{const h=host();h.show();h.close();h.ack();return !h.pending&&h.setup===1&&h.state.imports.length===0});
 // Original's old online flow actually assigns UID and automatic sync.
 test("legacy discovery must not silently arm sync",()=>{const h=host();h.show();if(h.click("Online address book")){h.click("Contacts — System internet accounts");h.ack();}return h.sync.adressbuchUid==="keep"&&!h.sync.beimStart});
 return checks;
}
const [canonical,projection,native]=process.argv.slice(2).map(p=>fs.readFileSync(p,"utf8"));
const section=projection.split("# BEGIN MAC_CONTACT_WIZARD_785")[1]?.split("# END MAC_CONTACT_WIZARD_785")[0];
if(!section)throw Error("apply patch first");
const blocks=[...section.matchAll(/'''([\s\S]*?)'''/g)].map(x=>x[1]);
if(blocks.length!==2||canonical.split(blocks[0]).length!==2)throw Error("source anchor mismatch");
const patched=canonical.replace(blocks[0],blocks[1]); Function(patched);
const before=run(canonical,native),after=run(patched,native);console.log(JSON.stringify({before,after},null,2));if(after.some(x=>!x.pass))process.exitCode=1;
