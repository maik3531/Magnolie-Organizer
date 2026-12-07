"use strict";
const fs=require("node:fs");
function audit(src) {
 const names=["isoVon","ausISO","gueltigesISO","tageDiff","muellGrundterminTrifft","muellAusnahmenNormalisieren","muellAusnahmeSetzen","muellAusnahmeEntfernen","muelltermineAm"];
 const fn=n=>{let s=src.indexOf("  function "+n+"(");if(s<0)throw Error(n);return src.slice(s,src.indexOf("\n  }",s)+4)};
 const make=new Function('const pad2=n=>String(n).padStart(2,"0"),S=v=>v==null?"":String(v),N=v=>Number(v)||0;const DATEN={muelltermine:[],einstellungen:{kalender:{muellkalenderAn:true}}};const muellImportVorkommen=(g,iso)=>g.importierteTermine.filter(t=>t.datum===iso);'+names.map(fn).join("\n")+';return {DATEN,set:muellAusnahmeSetzen,remove:muellAusnahmeEntfernen,project:muelltermineAm,normalize:muellAusnahmenNormalisieren};');
 let T=make(),g={id:"a",von:"2026-12-25",intervallTage:7},h={id:"b",von:"2026-12-25",intervallTage:7};T.DATEN.muelltermine=[g,h];let results=[];function check(n,ok){results.push({n,ok:!!ok})}
 check("two bins independently moved to same date",T.set(g,"2027-01-01","2027-01-02")&&T.set(h,"2027-01-01","2027-01-02")&&T.project("2027-01-02").map(x=>x.id).join(",")==="a,b");
 check("restore one keeps other replacement",T.remove(g,"2027-01-01")&&T.project("2027-01-01").map(x=>x.id).join(",")==="a"&&T.project("2027-01-02").map(x=>x.id).join(",")==="b");
 let z={id:"z",von:"2026-01-01",intervallTage:1};const date=n=>new Date(Date.UTC(2026,0,1+n)).toISOString().slice(0,10);for(let n=0;n<1024;n++)if(!T.set(z,date(n),""))throw Error("unexpected reject "+n);let before=JSON.stringify(z);
 check("1025th rejected without mutation",!T.set(z,date(1024),"")&&JSON.stringify(z)===before);
 check("remove and re-add at limit",T.remove(z,date(0))&&T.set(z,date(1024),"")&&z.muellAusnahmen.length===1024);
 T.DATEN.muelltermine=[z];check("limit survives JSON and projection",T.normalize(JSON.parse(JSON.stringify(z.muellAusnahmen))).length===1024&&T.project(date(0)).length===1&&T.project(date(1024)).length===0);
 let imp={id:"imp",von:"2026-12-25",intervallTage:7,importierteTermine:[{datum:"2027-01-01"}],muellAusnahmen:[{datum:"2027-01-01",ersatz:"2027-01-02"}]};T.DATEN.muelltermine=[imp];check("import ignores stray manual exception",T.project("2027-01-01").length===1&&T.project("2027-01-02").length===0&&!T.remove(imp,"2027-01-01"));return results;
}
if(process.argv.length<3)throw Error("Supply actual anwendung.js paths");
for(const path of process.argv.slice(2)){const results=audit(fs.readFileSync(path,"utf8"));console.log(JSON.stringify({path,results}));if(results.some(x=>!x.ok))process.exitCode=1;}
