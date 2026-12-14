"use strict";
// Refs #146: new lifecycle matrix, original functions and synthetic clock/bridge.
function checkLifecycle(source) {
 const a=source.indexOf("  const eigenesProfilTelefonGelesen = new WeakMap();"),b=source.indexOf("  let eigenesProfilTelefonKontext",a),c=source.indexOf("    eigenesProfilTelefon(result) {"),d=source.indexOf("    eigenesProfilOffice(nutzlast)",c);
 if([a,b,c,d].some(x=>x<0))throw Error("missing original methods");
 const make=new Function(source.slice(a,b)+"\nconst callback = ({\n"+source.slice(c,d)+`}).eigenesProfilTelefon;
 let DATEN={eigenesProfil:{data:{vorname:"Manual"}}},gesperrt=false,eigenesProfilTelefonAnfrage=null,eigenesProfilTelefonKontext=null;
 let now=1000, seq=0, tid=0, sent=[],writes=0,fall=0,merges=0;
 const timers=new Map();
 const mkPeer=(id="p",fp="f")=>({device_id:id,fingerprint:fp,own_device:true,remote_own_device:true,state:"online_wifi",contacts_read_available:true,capabilities:{items:{device_status:{versions:[7]}}}});
 let peer=mkPeer(), telefonStand={peers:[peer]};
 const performance={now:()=>now}, crypto={randomUUID:()=>String(++seq)}, setTimeout=(fn)=>{timers.set(++tid,fn);return tid;},clearTimeout=()=>{};
 const Bruecke={sende:(m)=>{sent.push(m);return true;}};
 const erganzeEigenprofilDaten=(draft,data)=>{if(!draft.foto && data.foto){draft.foto=data.foto;return true}return false};
 const planeSpeichern=()=>writes++, zeichneAlles=()=>{};
 return {request:(force=false)=>eigenesProfilTelefonAnfordern(()=>fall++,force),reply:(v,i=sent.length-1)=>callback({requestId:sent[i]?.requestId,device_id:sent[i]?.kennung,...v}),advance:(ms)=>now+=ms,count:()=>sent.length, data:()=>DATEN.eigenesProfil.data,writes:()=>writes,fall:()=>fall,merges:()=>merges,fire:(id)=>timers.get(id)(),pending:()=>eigenesProfilTelefonAnfrage?.requestId,
 peer:()=>peer,select:(id,fp)=>{peer=mkPeer(id,fp);telefonStand.peers=[peer]},replaceProfile:()=>{DATEN.eigenesProfil={data:{vorname:"Replacement"}}},switchBook:()=>{DATEN={eigenesProfil:{data:{vorname:"Other"}}}},context:()=>{eigenesProfilTelefonKontext={form:{isConnected:true},data:DATEN,profile:DATEN.eigenesProfil,merge:()=>merges++}}};`);
 const ok=(fp="f")=>({ok:true,fingerprint:fp,data:{foto:"synthetic"}});
 const unavailable={ok:false,state:"unavailable"};
 const tests=[
 ["timeout_then_late_reply_and_timer",h=>{h.request();h.fire(1);h.request();h.reply(ok(),0);h.fire(1);if(h.pending()!=="2"||h.writes()!==0)return false;h.reply(ok(),1);return h.count()===2&&h.writes()===1&&h.fall()===2&&!h.pending()}],
 ["peer_switch_isolated_cache_then_return_after_deadline",h=>{h.request();h.reply(unavailable);h.select("q","g");h.request();if(h.count()!==2)return false;h.reply(unavailable);h.select("p","f");h.request();if(h.count()!==2)return false;h.advance(300000);h.request();return h.count()===3}],
 ["revoked_own_device_before_reply",h=>{h.request();h.peer().own_device=false;h.reply(ok());if(h.writes()||h.pending())return false;h.peer().own_device=true;h.request();return h.count()===2}],
 ["revoked_remote_own_device_before_reply",h=>{h.request();h.peer().remote_own_device=false;h.reply(ok());if(h.writes()||h.pending())return false;h.peer().remote_own_device=true;h.request();return h.count()===2}],
 ["fingerprint_change_before_reply",h=>{h.request();h.select("p","g");h.reply(ok());if(h.writes()||h.pending())return false;h.request();h.reply(ok("g"));return h.count()===2&&h.writes()===1}],
 ["wrong_device_reply_does_not_consume_pending",h=>{h.request();h.reply({...ok(),device_id:"other"});if(h.pending()!=="1"||h.writes())return false;h.reply(ok());return h.writes()===1&&!h.pending()}],
 ["force_does_not_duplicate_pending_request",h=>{h.request();h.request(true);if(h.count()!==1)return false;h.fire(1);h.request(true);return h.count()===2}],
 ["replacement_profile_rejects_old_response",h=>{h.request();h.replaceProfile();h.reply(ok());if(h.writes()||h.data().foto||h.pending())return false;h.request();return h.count()===2}],
 ["connected_editor_merge_not_direct_write",h=>{h.context();h.request();h.reply(ok());h.request();return h.merges()===1&&h.writes()===0&&h.count()===1}],
 ["successful_other_peer_not_suppressed_by_negative_cache",h=>{h.request();h.reply(unavailable);h.select("q","g");h.request();h.reply(ok("g"));h.advance(300000);h.request();return h.count()===2&&h.writes()===1}],
 ["unavailable_new_book_does_not_inherit_cache",h=>{h.request();h.reply(unavailable);h.switchBook();h.request();return h.count()===2}],
 ["repeated_unavailable_renews_deadline",h=>{h.request();h.reply(unavailable);h.advance(300000);h.request();if(h.count()!==2)return false;h.reply(unavailable);h.advance(299999);h.request();if(h.count()!==2)return false;h.advance(1);h.request();return h.count()===3}],
 ["duplicate_late_reply_after_success_is_ignored",h=>{h.request();h.reply(ok());h.reply({...ok(),data:{foto:"other"}});return h.writes()===1&&h.data().foto==="synthetic"}],
 ];
 return tests.map(([name,fn])=>{try{return {name,ok:!!fn(make())}}catch(e){return {name,ok:false,error:String(e)}}});
}
function applyExact(s,section,rev=false) {
 const hunks=section.split(/^@@[^\n]*\n/m).slice(1);
 for(const chunk of hunks){let lines=chunk.split("\n").filter(l=>/^[ +\-]/.test(l));let a=lines.filter(l=>l[0]!=="+").map(l=>l.slice(1)).join("\n"),b=lines.filter(l=>l[0]!=="-").map(l=>l.slice(1)).join("\n");if(rev)[a,b]=[b,a];if(s.split(a).length!==2)throw Error("hunk not unique");s=s.replace(a,b)}
 return s;
}
if (typeof module !== "undefined" && require.main === module) { const fs=require("node:fs"); const [patchFile, sourceFile, platform]=process.argv.slice(2); const patch=fs.readFileSync(patchFile,"utf8"); const s=fs.readFileSync(sourceFile,"utf8"); const section=patch.split(/^diff --git /m).slice(1).find(x=>x.startsWith(platform==="windows"?"a/magnolie-organizer-windows/":"a/magnolie-organizer/")); const t=applyExact(s,section); if(applyExact(t,section,true)!==s)throw Error("reverse mismatch"); const before=checkLifecycle(s),after=checkLifecycle(t); console.log(JSON.stringify({before,after},null,2)); if(after.some(x=>!x.ok))process.exitCode=1; }
