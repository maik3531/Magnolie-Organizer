// Refs #860: extracted, unchanged desktop classification functions; no DOM/native app.
// node patches/dk-horsens-860-20261204/check-ui.cjs [checkout]
function check(s, rows) {
 const names=["feiertagRegionen","feiertagQuelltyp","feiertagGebietIstGewaehlt","istGanzerGesetzlicherFeiertag","istEchterFerientag","feiertagLand","feiertagPasstZurAuswahl","kalenderGebietGiltIn"];
 const extract=n=>{const a=s.indexOf("  function "+n+"(");if(a<0)throw Error(n);const end=s.indexOf("\n  }",a);return s.slice(a,end+4)};
 const a=s.indexOf("  const LAENDER = ["),b=s.indexOf("\n  ];",a);
 const route=s.split("\n").find(l=>l.startsWith("  const holidaySourceRouting = "));
 const D={einstellungen:{ort:{land:"DK",region:"",alleRegionen:false}}};
 const api=new Function("DATEN","msgid","_",s.slice(a,b+5)+"\n"+route+"\n"+names.map(extract).join("\n")+"\nreturn {istEchterFerientag,istGanzerGesetzlicherFeiertag,feiertagPasstZurAuswahl};")(D,x=>x,x=>x);
 let checks=0;
 for(const row of rows)for(const [country,region,expected] of [["DK","DK-HORSENS",true],["DK","DK-AARHUS",false],["DK","",false],["DE","DE-SN",false]]){
   Object.assign(D.einstellungen.ort,{land:country,region});
   if(api.istEchterFerientag(row)!==expected||api.istGanzerGesetzlicherFeiertag(row))throw Error("scope mismatch");
   checks+=2;
 }
 return checks;
}
if(typeof module!=="undefined")module.exports=check;
if(typeof require!=="undefined"&&require.main===module){
 const fs=require("node:fs"),p=require("node:path"),cp=require("node:child_process");
 const root=process.argv[2]||".",rows=JSON.parse(fs.readFileSync(p.join(__dirname,"evidence.json"))).rows;
 for(const [path,expected] of [["magnolie-organizer/web/anwendung.js","ec5f3fe5fb9328e273182517ba65ac4bf3fd8eca"],["magnolie-organizer-windows/app/web/anwendung.js","290a30d5d5772b3f8628e70acb93848a4fa9d4a1"]]){
   const blob=cp.execFileSync("git",["-C",root,"hash-object",path],{encoding:"utf8"}).trim();
   if(blob!==expected)throw Error("unexpected desktop source "+path);
   console.log(JSON.stringify({path,blob,checks:check(fs.readFileSync(p.join(root,path),"utf8"),rows)}));
 }
}
