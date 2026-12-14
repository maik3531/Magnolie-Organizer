"use strict";
// Refs #1213: independent name-only boundary matrix, not a GUI/SaveACK test.
// Usage: node 1213-name-boundary-matrix.js linux-before.js windows-before.js linux-after.js windows-after.js
// Inputs: exact pinned modules identified in the companion report.
const fields=[""," ","A","a","B","C","A|B","B|C","|","||","|A","A|","a||b","a|b|c","\"","\\","[","]",",",":","n:","e:","t:","[\"a\",\"b\"]","Ä","A\u0308","ß","ss","Ａ","Ａ｜Ｂ","🙂","𝄞","x\u0000y","\u2028","x\u2029y","  a   b  ","a b","a\tb","x\\\"|y","x|\\\"y"];
const cards=fields.flatMap((nachname,i)=>fields.map((vorname,j)=>({id:i+":"+j,nachname,vorname})));
function extract(s,n){
  const i=s.indexOf("function "+n+"(");
  if(i<0)throw Error("missing "+n);
  const end=s.indexOf("\n  }",i);
  if(end<0)throw Error("missing end "+n);
  return s.slice(i,end+4);
}
function matrix(source){
  const code=["kanonischerText","dublettenSchluessel","findeDubletten"].map(n=>extract(source,n)).join("\n");
  // Deliberately isolate names: email and telephone are absent from all fixtures.
  const execute=new Function("cards","const DATEN={kontakte:cards};const emailListe=()=>[],telefonListe=()=>[];"+code+"\nreturn {groups:findeDubletten(),normalized:cards.map(c=>[c.id,kanonischerText(c.nachname),kanonischerText(c.vorname)])};");
  function run(order){
    const a=execute(order), m=new Map();
    // Fieldwise oracle, not the implementation's serialized composite key.
    for(const [id,n,v] of a.normalized){
      if(!n&&!v)continue;
      if(!m.has(n))m.set(n,new Map());
      const sub=m.get(n);
      if(!sub.has(v))sub.set(v,[]);
      sub.get(v).push(id);
    }
    const expected=[...m.values()].flatMap(x=>[...x.values()]).filter(x=>x.length>1);
    const canon=x=>x.map(g=>g.slice().sort().join(",")).sort();
    const actual=a.groups.map(g=>g.map(c=>c.id));
    const byId=new Map(a.normalized.map(([id,n,v])=>[id,[n,v]]));
    const mixed=actual.filter(g=>g.some(id=>byId.get(id)[0]!==byId.get(g[0])[0]||byId.get(id)[1]!==byId.get(g[0])[1]));
    return {expectedGroups:expected.length,actualGroups:actual.length,mixedGroups:mixed.length,cardsInMixed:mixed.reduce((t,g)=>t+g.length,0),exact:JSON.stringify(canon(expected))===JSON.stringify(canon(actual))};
  }
  return {cards:cards.length,cases:[run(cards),run(cards.slice().reverse()),run(cards.slice().sort((a,b)=>a.id.split(":").reverse().join(":").localeCompare(b.id.split(":").reverse().join(":"))))]};
}
if(typeof module!=="undefined") module.exports=matrix;
if(typeof require!=="undefined"&&typeof module!=="undefined"&&require.main===module){
  const fs=require("node:fs");
  const names=process.argv.slice(2);
  if(names.length!==4)throw Error("Expected four pinned source files in documented order");
  const result=names.map(p=>({file:p,...matrix(fs.readFileSync(p,"utf8"))}));
  console.log(JSON.stringify(result,null,2));
  if(result.some((r,i)=>r.cases.some(c=>i<2?c.exact||c.mixedGroups===0:!c.exact||c.mixedGroups!==0))) process.exitCode=1;
}
