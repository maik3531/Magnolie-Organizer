'use strict';
const fs=require('node:fs');
function run(source,patched){function extract(n){const a=source.indexOf("  function "+n+"(");if(a<0)throw Error(n);return source.slice(a,source.indexOf("\n  }",a)+4)}const old=extract("mergeNotizen");const a='kanonischerText(n.titel) + "|" + kanonischerText(n.text)',b='kanonischerText(titel) + "|" + kanonischerText(text)';if(!old.includes(a)||!old.includes(b))throw Error("anchors");const candidate=old.replace(a,'JSON.stringify([kanonischerText(n.titel), kanonischerText(n.text)])').replace(b,'JSON.stringify([kanonischerText(titel), kanonischerText(text)])');const m=patched?candidate:old;const f=new Function("DATEN","zustand","uid","saeubereHtml","textZuHtml","zettel","_","isoHeute",[...["kanonischerText","saubereNotizAnhaenge","ersteZeile"].map(extract),m,"return mergeNotizen;"].join("\n"));const clone=x=>JSON.parse(JSON.stringify(x));const A={titel:"A|B",text:"C"},B={titel:"A",text:"B|C"};const att={name:"a.png",daten:"data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR1sAAAAASUVORK5CYII="};const tests=[
["batch forward",[],[A,B],[2,0,0]],
["batch reverse",[],[B,A],[2,0,0]],
["existing A",[{...A,id:"old"}],[B],[1,0,0]],
["existing B",[{...B,id:"old"}],[A],[1,0,0]],
["empty text versus empty title",[],[{titel:"A|",text:""},{titel:"A",text:"|"}],[2,0,0]],
["quotes and backslashes",[],[{titel:'A"\\|B',text:"C"},{titel:'A"\\',text:"B|C"}],[2,0,0]],
["same canonical title/text",[],[{titel:" Ä  B ",text:"Straße"},{titel:"a b",text:"STRASSE"}],[1,1,0]],
["exact repeat",[],[A,A],[1,1,0]],
["separate attachment name",[],[{...A,anhaenge:[att]},{...A,anhaenge:[{...att,name:"b.png"}]}],[2,0,0]],
["same attachment different ids",[],[{...A,anhaenge:[{...att,id:"1"}]},{...A,anhaenge:[{...att,id:"2"}]}],[1,1,0]],
["invalid list remains skipped",[],[{...A,anhaenge:[att,{name:"bad",daten:"invalid"}]}],[0,0,1]],
["same attachment collision",[],[{...A,anhaenge:[att]},{...B,anhaenge:[att]}],[2,0,0]],
["blank note skipped",[],[{titel:" ",text:" "}],[0,0,1]],
["existing exact duplicate",[{...A,id:"old"}],[A],[0,1,0]],
["distinct non-pipe titles",[],[{titel:"A",text:"C"},{titel:"B",text:"C"}],[2,0,0]]
];return tests.map(([name,existing,input,expected])=>{const d={notizen:clone(existing),notizbuecher:[{id:"b"}]};let i=0;const copy=clone(input),initial=JSON.stringify(d.notizen);const merge=f(d,{notizen:{notizbuchId:"b"}},()=>`generated-${++i}`,()=>"",x=>x,()=>{},x=>x,()=>"2026-12-05");const z=merge(copy);const observed=[z.neu,z.doppelt,z.uebersprungen];const preserved=JSON.stringify(d.notizen.slice(0,existing.length))===initial&&JSON.stringify(input)===JSON.stringify(copy);const pass=JSON.stringify(expected)===JSON.stringify(observed)&&preserved&&d.notizen.length===existing.length+expected[0]&&d.notizen.slice(existing.length).every(n=>n.notizbuchId==="b");return {name,expected,observed,preserved,pass}})}
if(process.argv.length<3)throw Error('Usage: node note-import-regression.cjs <anwendung.js> [<anwendung.js> ...]');
const result=process.argv.slice(2).map(path=>({path,before:run(fs.readFileSync(path,'utf8'),false),after:run(fs.readFileSync(path,'utf8'),true)}));
console.log(JSON.stringify(result,null,2));
if(result.some(r=>r.after.some(t=>!t.pass)||r.before.filter(t=>t.pass).length!==8))process.exitCode=1;
