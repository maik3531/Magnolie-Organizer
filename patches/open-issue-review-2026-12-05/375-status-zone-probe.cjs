"use strict";
const cp=require("node:child_process"), assert=require("node:assert/strict");
const pins=process.argv.slice(2);
if(!pins.length) pins.push("a70e3f2ee2cdaf3480757d9c871b3ac7f060820b","e002438e3594f0102c76f7ca9370ab6602b55584");
const read=(ref,path)=>cp.execFileSync("git",["show",ref+":"+path],{encoding:"utf8",maxBuffer:16*1024*1024});
const load=s=>{let m={exports:{}};new Function("module",s)(m);return m.exports};
const fn=(s,n)=>{let a=s.indexOf("function "+n+"(");assert.ok(a>=0,n);let b=s.indexOf("\n  }",a);assert.ok(b>=0,n+" end");return s.slice(a,b+4)};
const cases=[
  [
    "Berlin year rollover",
    "Europe/Berlin",
    "2026-12-31T23:30:00Z",
    "2027-01-01",
    "00:30",
    "manual"
  ],
  [
    "New York previous day",
    "America/New_York",
    "2027-01-01T00:15:00Z",
    "2026-12-31",
    "19:15",
    "auto_wifi"
  ],
  [
    "Kathmandu fractional offset",
    "Asia/Kathmandu",
    "2026-12-07T01:20:00Z",
    "2026-12-07",
    "07:05",
    "auto_connection"
  ],
  [
    "Berlin DST before",
    "Europe/Berlin",
    "2026-03-29T00:59:00Z",
    "2026-03-29",
    "01:59",
    "auto_wifi"
  ],
  [
    "Berlin DST after",
    "Europe/Berlin",
    "2026-03-29T01:00:00Z",
    "2026-03-29",
    "03:00",
    "manual"
  ],
  [
    "Berlin fold early",
    "Europe/Berlin",
    "2026-10-25T00:30:00Z",
    "2026-10-25",
    "02:30",
    "manual"
  ],
  [
    "Berlin fold late",
    "Europe/Berlin",
    "2026-10-25T01:30:00Z",
    "2026-10-25",
    "02:30",
    "auto_connection"
  ],
  [
    "Tokyo year rollover",
    "Asia/Tokyo",
    "2026-12-31T15:00:00Z",
    "2027-01-01",
    "00:00",
    "auto_wifi"
  ]
];
let passed=0;
for(const ref of pins){
 const tz="port-adapters/timezones/";
 const port=load(read(ref,tz+"port-runtime.js"))(load(read(ref,tz+"resolver.js")),read(ref,tz+"tzdb-2026egtz.json"),JSON.parse(read(ref,tz+"provenance.json")),()=>"Europe/Berlin");
 for(const path of ["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"]){
  const s=read(ref,path),code=["organizerZeitzone","formatGebiet","datumText","aktualisiereGeraeteSyncStatus"].map(n=>fn(s,n)).join("\n");
  const getText=new Function("document","telefonStand","offenesGeraet","DATEN","MagnolieTime","window","_","uebersetzt",code+"\naktualisiereGeraeteSyncStatus();");
  for(const [name,zone,stamp,date,time,trigger] of cases){
   const node={textContent:""},peer={device_id:"phone",auto_wifi:trigger==="manual",personal_sync_last_success:{format:1,trigger,finished_ms:Date.parse(stamp)}},DATEN={einstellungen:{regional:{timeZone:zone,formatLocale:"en-GB",hourCycle:"h23"}}};
   const tr=(key,values)=>key.replace(/%\((\w+)\)s/g,(_,k)=>values[k]);
   getText({querySelector:()=>node},{peers:[peer]},"phone",DATEN,port,{MagnolieI18n:{locale:()=>"en"}},x=>x,tr);
   const [y,m,d]=date.split("-");
   assert.equal(node.textContent,"Personal synchronization: Last synchronized: "+d+"/"+m+"/"+y+", "+time+". · "+(trigger==="manual"?"Manually":"Automatic"),ref+" "+path+" "+name);passed++;
  }
 }
}
console.log(passed+" method conditions passed; no native GUI/transport test.");
