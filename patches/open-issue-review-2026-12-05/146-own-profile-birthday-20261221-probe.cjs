// Run: node 146-own-profile-birthday-20261221-probe.cjs PATH [PATH ...]
// Each file must be an unpatched Linux or Windows source from the report.
const fs=require("node:fs");
const old="    for (const key of [\"vorname\", \"nachname\", \"firma\", \"strasse\", \"plz\", \"ort\", \"land\", \"notiz\", \"geburtstag\"])\n      if (!String(draft[key] || \"\").trim() && typeof remote[key] === \"string\" && remote[key]) draft[key] = remote[key];";
const repl="    for (const key of [\"vorname\", \"nachname\", \"firma\", \"strasse\", \"plz\", \"ort\", \"land\", \"notiz\"])\n      if (!String(draft[key] || \"\").trim() && typeof remote[key] === \"string\" && remote[key]) draft[key] = remote[key];\n    if (!String(draft.geburtstag || \"\").trim() && gueltigesJahresdatum(remote.geburtstag) &&\n        (draft.profilJahrestage == null || Array.isArray(draft.profilJahrestage)) &&\n        !(draft.profilJahrestage || []).some(value => value && istGeburtstagTyp(value.typ))) {\n      const jahrUnbekannt = gueltigesTeildatum(remote.geburtstag);\n      draft.geburtstag = remote.geburtstag;\n      draft.geburtstagJahrUnbekannt = jahrUnbekannt;\n      draft.profilJahrestage = [...(draft.profilJahrestage || []),\n        { typ: \"birthday\", datum: remote.geburtstag, jahrUnbekannt }];\n    }";
function extract(s,n){const i=s.indexOf("  function "+n+"(");if(i<0)throw Error(n);const e=s.indexOf("\n  }",i);if(e<0)throw Error(n+" end");return s.slice(i,e+4)}
function host(s){
 const names=["kanonischerEntwurf","kanonischerText","jahrestagTypId","jahrestagsArt","istGeburtstagTyp","isoVon","ausISO","gueltigesISO","gueltigesTeildatum","gueltigesJahresdatum","erganzeEigenprofilDaten"];
 const jt=s.match(/  const JT_TYPEN = \[[\s\S]*?\n  \];/)?.[0];if(!jt)throw Error("JT_TYPEN");
 const line=s.match(/    const vorhandeneEreignisse = eigenesProfil \?[\s\S]*? : \[\];/)?.[0];if(!line)throw Error("editor init");
 const mapping=s.match(/    const ereignisse = vorhandeneEreignisse\.length[\s\S]*?: \[\{ id: "", typ: "", datum: "", jahrUnbekannt: false \}\];/)?.[0];if(!mapping)throw Error("editor mapping");
 const save=s.match(/        data\.profilJahrestage = ereignisse\.filter\(value => gueltigesJahresdatum\(value\.datum\)\);\n        data\.geburtstag = data\.profilJahrestage\.find\(value => istGeburtstagTyp\(value\.typ\)\)\?\.datum \|\| "";/)?.[0];if(!save)throw Error("editor save");
 return Function(`const _=x=>x,msgid=x=>x,pad2=x=>String(x).padStart(2,"0"),kopie=x=>JSON.parse(JSON.stringify(x));
 const telefonListe=x=>[],emailListe=x=>[],emailEintragListe=x=>[],anschriftListe=x=>[],sauberesFoto=x=>false;
 const setzeTelefonListe=()=>{},setzeEmailListe=()=>{},setzeAnschriftListe=()=>{};
 ${jt}\nconst JT_TYPEN_NACH_ID=new Map(JT_TYPEN.map(t=>[t[0],t]));\n${names.map(n=>extract(s,n)).join("\n")}
 function reopen(k){const eigenesProfil=true;${line}\n${mapping}\nconst data={};${save}\nreturn data}
 return {merge:erganzeEigenprofilDaten,reopen};`)();
}
function tests(h){
 const cases=[];const add=(name,fn)=>{try{cases.push({name,pass:!!fn()})}catch(e){cases.push({name,pass:false,error:String(e)})}};
 const wedding={id:"w1",typ:"wedding-anniversary",datum:"2010-06-07"};
 add("other event then phone birthday survives editor save",()=>{const d={profilJahrestage:[wedding]};h.merge(d,{geburtstag:"1980-03-04"});const x=h.reopen(d);return x.geburtstag==="1980-03-04"&&x.profilJahrestage.length===2&&x.profilJahrestage[0].id==="w1"});
 add("partial leap-day stored with unknown-year marker",()=>{const d={profilJahrestage:[wedding]};h.merge(d,{geburtstag:"--02-29"});return h.reopen(d).geburtstag==="--02-29"&&d.profilJahrestage[1]?.jahrUnbekannt===true&&d.geburtstagJahrUnbekannt===true});
 add("reject invalid birthday while keeping other enrichment",()=>{const d={profilJahrestage:[wedding]};h.merge(d,{geburtstag:"2023-02-29",vorname:"Synthetic"});return !d.geburtstag&&d.vorname==="Synthetic"&&d.profilJahrestage.length===1});
 add("existing typed birthday with missing scalar not overwritten",()=>{const d={profilJahrestage:[{id:"b",typ:"Geburtstag",datum:"1982-03-04"}]};const before=JSON.stringify(d);return h.merge(d,{geburtstag:"1990-01-01"})===false&&JSON.stringify(d)===before});
 add("manual scalar birthday unchanged",()=>{const d={geburtstag:"1982-03-04"};const before=JSON.stringify(d);return h.merge(d,{geburtstag:"1990-01-01"})===false&&JSON.stringify(d)===before});
 add("new empty profile roundtrip",()=>{const d={};h.merge(d,{geburtstag:"1980-03-04"});return h.reopen(d).geburtstag==="1980-03-04"});
 add("repeat same birthday no duplicate or change",()=>{const d={profilJahrestage:[]};h.merge(d,{geburtstag:"1980-03-04"});const before=JSON.stringify(d);return h.merge(d,{geburtstag:"1980-03-04"})===false&&JSON.stringify(d)===before});
 add("malformed event container preserved without incompatible scalar",()=>{const d={profilJahrestage:{unexpected:1}};const before=JSON.stringify(d);return h.merge(d,{geburtstag:"1980-03-04"})===false&&JSON.stringify(d)===before});
 return cases;
}
function probe(s){if(s.split(old).length!==2)throw Error("nonunique context");const p=s.replace(old,repl);if(p.replace(repl,old)!==s)throw Error("reverse");Function(p);return {before:tests(host(s)),after:tests(host(p)),syntax:true,reverse:true};}
if(require.main===module){const inputs=process.argv.slice(2);if(!inputs.length)throw Error("Pass unpatched source files");const results=inputs.map(path=>({path,...probe(fs.readFileSync(path,"utf8"))}));console.log(JSON.stringify(results,null,2));if(results.some(r=>r.before.filter(c=>c.pass).length!==3||r.after.some(c=>!c.pass)))process.exitCode=1;}
module.exports={probe};
