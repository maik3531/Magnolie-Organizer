"use strict";
// Only synthetic rows, captured bridge, no real transport.
const fs=require("node:fs");
function runSuite(source) {
  const start=source.indexOf("  function pruefeSmsPlanung()"),end=source.indexOf("\n  function oeffneSmsDialog",start);
  if(start<0||end<=start)throw Error("Originalmethoden fehlen");
  const methods=source.slice(start,end);
  const factory=new Function("rows","enabled",`
    const DATEN={einstellungen:{adressen:{smsSchedulingEnabled:enabled}},smsPlanung:rows,smsVerlauf:[]};
    let smsPlanungsTimer=null,smsPlanungsHinweisGezeigt=false,initialisiert=true,antwortErhalten=true,gesperrt=false;
    const smsPlanFreigaben=new WeakSet(),acks=[],calls=[],notices=[];
    let telefonStand={kdeconnect:{available:true,device_id:"synthetic-device",device_fingerprint:"synthetic-fingerprint"}};
    const Bruecke={vorhanden:true,sende:(ignored)=>{calls.push("captured-only");return true;}};
    const Date={now:()=>1000}; const clearTimeout=()=>{},setTimeout=()=>1;
    const _=s=>s,zettel=s=>notices.push(s),telefonSchluessel=s=>s,telefonHeimatland=()=>"DE";
    const nachDauerhaftemSpeichern=(ok,fail)=>acks.push({ok,fail}),planeSpeichern=()=>{};
    ${methods}
    return {DATEN,acks,calls,notices,tick:pruefeSmsPlanung,status:aktualisiereSmsPlanung,hold:r=>smsPlanFreigaben.add(r),release:r=>smsPlanFreigaben.delete(r),enable:v=>DATEN.einstellungen.adressen.smsSchedulingEnabled=v};
  `);
  const row=(id,status,zeit)=>({id,status,zeit,nummer:"fixture",text:"synthetic",land:"DE",kontaktId:"",clientRef:status==="planned"||status==="paused"?"":"plan:"+id,fehler:""});
  const result=[];
  const test=(name,fn)=>{try{if(fn()!==true)throw Error("assertion failed");result.push({name,ok:true});}catch(e){result.push({name,ok:false,error:String(e)});}};
  const terminal=["paused","queued","submitted","uncertain","sent","failed"];
  for(const status of terminal)test("isolated "+status+" remains unchanged",()=>{const r=row("x",status,1),b=factory([r],true),before=JSON.stringify(r);b.tick();return JSON.stringify(r)===before&&b.acks.length===0&&b.calls.length===0;});
  for(const enabled of [false,null,0,"true",undefined])test("disabled "+String(enabled)+" preserves mixed rows",()=>{const rs=[row("due","planned",1),row("restore","paused",2),row("queued","queued",3)],b=factory(rs,enabled),before=JSON.stringify(rs);b.tick();b.tick();return JSON.stringify(rs)===before&&b.acks.length===0&&b.calls.length===0&&b.notices.length===1;});
  test("mixed statuses, approval pending, earliest eligible selected",()=>{const rs=[row("later","planned",900),row("restored","paused",1),row("pending-approval","planned",2),row("future","planned",1001),row("earliest","planned",500),...terminal.slice(1).map((s,i)=>row("terminal"+i,s,5+i))];const b=factory(rs,true);b.hold(rs[2]);b.tick();const correct=rs[4].status==="submitting"&&rs[0].status==="planned"&&rs[2].status==="planned"&&rs[1].status==="paused"&&rs[3].status==="planned"&&b.calls.length===0&&b.acks.length===1;b.tick();return correct&&b.acks.length===1&&b.calls.length===0;});
  test("future-only and exact time boundary",()=>{const rs=[row("future","planned",1001)],b=factory(rs,true);b.tick();if(b.acks.length!==0)return false;rs.push(row("exact","planned",1000));b.tick();return b.acks.length===1&&rs[1].status==="submitting"&&rs[0].status==="planned"&&b.calls.length===0;});
  test("approval pending is not selected until separately released",()=>{const r=row("p","planned",1),b=factory([r],true);b.hold(r);b.tick();if(b.acks.length||r.status!=="planned")return false;b.release(r);b.tick();return b.acks.length===1&&r.status==="submitting"&&b.calls.length===0;});
  test("pause/resume preserves restored rows and serializes reservations",()=>{const rs=[row("paused","paused",1),row("due","planned",2),row("other","planned",3)],b=factory(rs,false);b.tick();b.enable(true);b.tick();if(b.acks.length!==1||rs[1].status!=="submitting")return false;b.enable(false);b.acks.shift().ok();if(rs[1].status!=="planned"||b.calls.length!==0)return false;b.tick();b.enable(true);b.tick();return b.acks.length===1&&rs[1].status==="submitting"&&rs[0].status==="paused"&&rs[2].status==="planned"&&b.calls.length===0;});
  test("same due time stable first entry",()=>{const rs=[row("first","planned",50),row("second","planned",50)],b=factory(rs,true);b.tick();return rs[0].status==="submitting"&&rs[1].status==="planned"&&b.acks.length===1&&b.calls.length===0;});
  test("existing submitting row prevents another reservation",()=>{const rs=[row("inflight","submitting",500),row("due","planned",1)],b=factory(rs,true);b.tick();return rs[1].status==="planned"&&b.acks.length===0&&b.calls.length===0;});
  return result;
}
const paths=process.argv.slice(2);if(paths.length!==2)throw Error("Pass Linux and Windows original web files");let failed=0;for(const p of paths){const r=runSuite(fs.readFileSync(p,"utf8"));console.log(JSON.stringify({path:p,cases:r},null,2));failed+=r.filter(x=>!x.ok).length;}process.exitCode=failed?1:0;
