"use strict";
// Reproduction harness for the bounded method test, no device or native connection.
// node this.cjs old-linux.js new-linux.js old-windows.js new-windows.js
const fs=require("node:fs");
function checkSource(s) {
  const start=s.indexOf("    telefonSmsEmpfangen(nutzlast) {");
  const end=s.indexOf("\n    telefonAntwort(nutzlast)",start);
  if(start<0||end<0) throw new Error("method boundary not found");
  const code=s.slice(start,end).trim().replace(/,$/,"");
  const make=new Function("DATEN","adressLandCode","telefonSchluessel","telefonListe","planeSpeichern","offenerSmsChat","zeichneSmsVerlauf","kontaktName","Bruecke","return ({"+code+"}).telefonSmsEmpfangen;");
  const stamp=Date.now(),num="+12025550123",phone="fixture-a",other="fixture-b",txt="fixture text";
  const ev=(sms,device=phone,thread="t1",extra={})=>({from:num,incoming:false,text:txt,timestamp_ms:stamp,device_id:device,thread_id:thread,sms_id:sms,notify:true,...extra});
  const pending=(id,device=phone)=>({id:"local:"+id,clientRef:id,nummer:num,richtung:"ausgang",text:txt,zeit:stamp,status:"queued",weg:"kde",geraet:device});
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const id=(sms,dev=phone,thread="t1")=>"kde:"+dev+":"+thread+":"+sms;
  const cases=[];
  function check(name,rows,actions,verify){
    const book={smsVerlauf:JSON.parse(JSON.stringify(rows)),kontakte:[],einstellungen:{erinnerung:{stil:"fixture"},adressen:{smsBenachrichtigungDauer:0}}};
    let saves=0; const messages=[];
    const method=make(book,()=>"US",v=>String(v||""),()=>[],()=>{saves++},null,()=>{},()=>"",{sende:m=>messages.push(m)});
    try{for(const e of actions)method(e);const actual=book.smsVerlauf;
      cases.push({name,pass:!!verify(actual,saves,messages),rows:actual.length,saves,notifications:messages.length});
    }catch(e){cases.push({name,pass:false,error:String(e)})}
  }
  check("four distinct identities plus exact replay",[],[ev("1"),ev("2"),ev("1"),ev("1",other),ev("1",phone,"t2")],(a,s,m)=>same(a.map(r=>r.id),[id("1"),id("2"),id("1",other),id("1",phone,"t2")])&&s===4&&m.length===0);
  for(const [name,rows,device] of [["different device",[pending("a")],other],["unbound legacy",[pending("b","")],phone],["two pending",[pending("c"),pending("d")],phone],["same device",[pending("e")],phone]]){
    check(name,rows,[ev("3",device),ev("3",device)],(a,s,m)=>same(a.slice(0,rows.length),rows)&&a.length===rows.length+1&&a.at(-1).id===id("3",device)&&s===1&&m.length===0)
  }
  check("outgoing exact duplicate",[],[ev("x"),ev("x")],(a,s,m)=>a.length===1&&s===1&&m.length===0);
  check("incoming exact duplicate",[pending("q")],[ev("y",phone,"t1",{incoming:true}),ev("y",phone,"t1",{incoming:true})],(a,s,m)=>a.length===2&&same(a[0],pending("q"))&&m.length===1&&s===1);
  check("empty text",[],[ev("z",phone,"t1",{text:""})],(a,s,m)=>a.length===0&&s===0&&m.length===0);
  return {pass:cases.filter(c=>c.pass).length,total:cases.length,cases};
}
if(process.argv.length!==6)throw new Error("four explicitly pinned sources required");
const results=process.argv.slice(2).map(path=>({path,...checkSource(fs.readFileSync(path,"utf8"))}));
console.log(JSON.stringify(results,null,2));
if(results.map(x=>x.pass).join(",")!=="2,8,2,8")process.exitCode=1;
