// #258, controlled method probe. Usage: node script.cjs linux.js windows.js
const fs=require("node:fs");
const crypto=require("node:crypto");
async function probe(source){
 const a=source.indexOf("  async function sichereZeitzonenVerankerung(signal) {"),b=source.indexOf("  function mcpEintragsZeitzonenWerkzeuge()",a);
 if(a<0||b<a)throw Error("method extraction failed");
 const product=source.slice(a,b);
 const factory=new Function(`
 let DATEN, gesperrt=false, restore=false, pending=null, nativeCalls=[], order=[], mode="ok";
 const clone=x=>JSON.parse(JSON.stringify(x)), kopie=clone;
 const baseline={language:"de",formatLocale:"de-DE",hourCycle:"h23",firstDayOfWeek:"monday",temperatureUnit:"celsius",timeZone:"Europe/Berlin",homeCountry:"DE",weekRule:"iso",timeZoneManagement:"manual",timeZoneDetection:"system",timeZoneManual:"Europe/Berlin",timeZoneCalendarDisplay:"own",timeZoneTaskDisplay:"own",timeZoneDetectedSource:"manual",timeZoneDetectedAt:"0"};
 DATEN={syncEpoch:"A",einstellungen:{regional:clone(baseline)},termine:[{id:"synthetic",zeit:"09:00"}]};
 const initial=DATEN, signal={aborted:false};
 class ToolError extends Error{constructor(code,msg){super(msg);this.code=code;}}
 const MagnolieMcp={ToolError};
 const mcpEditorPruefen=()=>{if(restore||gesperrt)throw new ToolError("native_busy","busy")};
 const eigeneIanaZeitzone=()=>DATEN.einstellungen.regional.timeZone;
 const zeitzonenVerankerungsPlan=(book,zone)=>book.termine.map(entry=>({entry,before:JSON.stringify(entry),next:{anchor:zone}}));
 const planeSpeichern=()=>order.push("plan");
 const nachDauerhaftemSpeichern=(ok,fail)=>{pending={ok,fail};order.push("save_wait")};
 const personalSyncHash=async s=>s;
 const gueltigeIanaZeitzone=x=>["system","Europe/Berlin","Asia/Tokyo"].includes(x)?x:"";
 const mcpSchreiben=async(s,fn)=>fn();
 const mcpNativeAufruf=async(cmd,args)=>{if(cmd==="regional_einstellungen_status")return {ok:true,regional:clone(baseline),time_zone_preview_version:1,book_source:"a".repeat(64)};if(cmd!=="regional_einstellungen")throw Error("unexpected native command");nativeCalls.push(clone(args));order.push("native_write");if(mode==="conflict")return {ok:false,code:"source_changed"};if(mode==="mismatch")return {ok:true,regional:clone(baseline)};return {ok:true,regional:clone(args.regional)};};
 const wendeRegionaleEinstellungenDatenAn=v=>{order.push("apply");Object.assign(DATEN.einstellungen.regional,v)};
 ${product}
 return {initial,signal,get current(){return DATEN},get pending(){return pending},nativeCalls,order,replace(){DATEN=clone(DATEN)},epoch(){DATEN.syncEpoch="B"},edit(){DATEN.termine[0].zeit="10:00"},lock(){gesperrt=true},restore(){restore=true},setMode(x){mode=x},tools:mcpRegionaleEinstellungenWerkzeuge()};
 `);
 const cases=[["success","ok"],["failed_anchor_save","save_failed"],["identical_reopen","source_changed"],["epoch_change","source_changed"],["edit_during_save","source_changed"],["abort_during_save","source_changed"],["lock_during_save","source_changed"],["restore_during_save","native_busy"],["native_conflict","source_changed"],["readback_mismatch","invalid_result"]];
 const out=[];
 for(const [name,wanted] of cases){
  const h=factory(), read=await h.tools[0].call({},h.signal);
  const work=h.tools[1].call({expected_revision:read.revision,time_zone:"Asia/Tokyo"},h.signal).then(v=>({code:"ok",v}),e=>({code:e.code||String(e)}));
  for(let i=0;i<30&&!h.pending;i++)await Promise.resolve();
  if(!h.pending)throw Error(name+": no anchor save pending");
  const pre=h.nativeCalls.length===0&&h.initial.termine[0].anchor==="Europe/Berlin"&&h.initial.einstellungen.regional.timeZone==="Europe/Berlin";
  if(name==="identical_reopen")h.replace();
  if(name==="epoch_change")h.epoch();
  if(name==="edit_during_save")h.edit();
  if(name==="abort_during_save")h.signal.aborted=true;
  if(name==="lock_during_save")h.lock();
  if(name==="restore_during_save")h.restore();
  if(name==="native_conflict")h.setMode("conflict");
  if(name==="readback_mismatch")h.setMode("mismatch");
  h.order.push("ack");
  if(name==="failed_anchor_save")h.pending.fail();else h.pending.ok();
  const actual=await work, expectsNative=["success","native_conflict","readback_mismatch"].includes(name);
  const expectedZone=name==="success"?"Asia/Tokyo":"Europe/Berlin";
  const ok=pre&&actual.code===wanted&&h.nativeCalls.length===(expectsNative?1:0)&&h.current.einstellungen.regional.timeZone===expectedZone&&(!expectsNative||(h.nativeCalls[0].expectedBookSource==="a".repeat(64)&&h.nativeCalls[0].expectedRegional.timeZone==="Europe/Berlin"&&h.order.indexOf("ack")<h.order.indexOf("native_write")));
  out.push({name,expected:wanted,actual:actual.code,nativeWrites:h.nativeCalls.length,zone:h.current.einstellungen.regional.timeZone,order:h.order,ok});
 }
 return out;
}
(async()=>{const refs=[{"path":"magnolie-organizer/web/anwendung.js","blob":"dcd3aa2e9cc8eb0c2b20a09ccb9acfc4be796fb8"},{"path":"magnolie-organizer-windows/app/web/anwendung.js","blob":"1cba770d8b63bf0564a809e222bef2070815e1c0"}];const output=[];for(let i=0;i<2;i++){const buf=fs.readFileSync(process.argv[i+2]);const sha=crypto.createHash("sha1").update("blob "+buf.length+"\0").update(buf).digest("hex");if(sha!==refs[i].blob)throw Error("wrong blob "+sha);output.push({...refs[i],cases:await probe(buf.toString("utf8"))})}console.log(JSON.stringify(output,null,2));if(output.some(x=>x.cases.some(c=>!c.ok)))process.exitCode=1;})().catch(e=>{console.error(e);process.exitCode=1});
