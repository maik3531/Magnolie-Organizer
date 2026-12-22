"use strict";
const fs=require("node:fs");
const probe=function(source) {
 const begin=source.indexOf("          let events = anniversaries === undefined ? kopie(base.profilJahrestage");
 const end=source.indexOf("\n          return { id: wendeEigenprofilDatenAn(data).id };",begin);
 if(begin<0||end<0)throw Error("MCP event block not found");
 const helper=name=>{const start=source.indexOf("  function "+name+"(");if(start<0)throw Error(name);const first=source.indexOf("\n",start);if(source.slice(start,first).trimEnd().endsWith("}"))return source.slice(start,first);return source.slice(start,source.indexOf("\n  }",start)+4);};
 const typesStart=source.indexOf("  const JT_TYPEN = ["),typesEnd=source.indexOf("\n  ];",typesStart)+5;
 const types=source.slice(typesStart,typesEnd);
 const helpers=["kopie","pad2","isoVon","ausISO","gueltigesISO","gueltigesTeildatum","gueltigesJahresdatum","kanonischesJahresdatum","kanonischerText","jahrestagTypId","jahrestagsArt","istGeburtstagTyp"].map(helper).join("\n");
 const f=new Function("base","anniversaries","birth_date",`const data={...base};const MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code}}};const msgid=x=>x,_=x=>x;${types}\nconst JT_TYPEN_NACH_ID=new Map(JT_TYPEN.map(t=>[t[0],t]));\n${helpers}\n${source.slice(begin,end)}\nreturn data;`);
 const w={id:"wedding",typ:"wedding-anniversary",datum:"2020-01-02",extra:"keep"};
 const b={id:"typed",typ:"birthday",datum:"1980-03-04"};
 const cases=[
 ["legacy-full",{geburtstag:"1979-03-04",profilJahrestage:[w]},undefined,undefined,"1979-03-04",false,true],
 ["legacy-partial",{geburtstag:"--02-29",geburtstagJahrUnbekannt:true,profilJahrestage:[w]},undefined,undefined,"--02-29",true,true],
 ["legacy-flag",{geburtstag:"1604-02-29",geburtstagJahrUnbekannt:true,profilJahrestage:[w]},undefined,undefined,"--02-29",true,true],
 ["empty-list",{geburtstag:"1979-03-04",profilJahrestage:[]},undefined,undefined,"1979-03-04",false,false],
 ["absent-list",{geburtstag:"--02-29"},undefined,undefined,"--02-29",true,false],
 ["typed-precedence",{geburtstag:"1979-03-04",profilJahrestage:[w,b]},undefined,undefined,"1980-03-04",false,true],
 ["explicit-clear",{geburtstag:"--02-29",geburtstagJahrUnbekannt:true,profilJahrestage:[w]},undefined,"","",false,true],
 ["explicit-list",{geburtstag:"--02-29",geburtstagJahrUnbekannt:true,profilJahrestage:[w]},[{id:"replacement",type:"anniversary",date:"2021-01-01"}],undefined,"",false,false],
 ["explicit-new",{geburtstag:"--02-29",geburtstagJahrUnbekannt:true,profilJahrestage:[w]},undefined,"1981-05-06","1981-05-06",false,true],
 ["invalid-new",{geburtstag:"1979-03-04",profilJahrestage:[w]},undefined,"--02-30","invalid_date",false,true],
 ["invalid-scalar-no-list",{geburtstag:"--02-30"},undefined,undefined,"invalid_date",false,false],
 ["no-birthday",{profilJahrestage:[w]},undefined,undefined,"",false,true]
 ];
 return cases.map(([name,base,ann,date,expected,unknown,wedding])=>{const snapshot=JSON.stringify(base);try{const d=f(base,ann,date);const birthdays=d.profilJahrestage.filter(x=>x.typ==="birthday");const ok=d.geburtstag===expected&&!!d.geburtstagJahrUnbekannt===unknown&&birthdays.length===(expected?1:0)&&(!wedding||JSON.stringify(d.profilJahrestage.find(x=>x.id==="wedding"))===JSON.stringify(w))&&JSON.stringify(base)===snapshot;return {name,ok,actual:d.geburtstag,unknown:!!d.geburtstagJahrUnbekannt};}catch(e){return {name,ok:e.code===expected&&JSON.stringify(base)===snapshot,actual:e.code||String(e)}}});
};
for(const path of process.argv.slice(2)){const results=probe(fs.readFileSync(path,"utf8"));console.log(JSON.stringify({path,results},null,2));if(results.some(x=>!x.ok))process.exitCode=1;}
