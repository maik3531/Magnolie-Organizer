// Usage: node this-file.cjs pinned-anwendung.js 441-frontend-rebased.patch
// The original production functions are executed with a synthetic book and
// controlled UI helpers. This is not a native SaveACK/GUI test.
function probe(fullSource, patchText) {
 const begin=fullSource.indexOf("  function syncKontaktLoeschmarkenAbgleichen");
 const end=fullSource.indexOf("    return nutzlast;\n  }",begin);
 if(begin<0||end<0) throw Error("Source boundary missing");
 const src=fullSource.slice(begin,end+"    return nutzlast;\n  }".length);
 let patched=src, applied=0;
 const patch=patchText.split("diff --git a/magnolie-organizer-windows/app/web/anwendung.js")[1].split("diff --git ")[0];
 for(const h of patch.split(/^@@.*@@.*$/m).slice(1)){
  const l=h.trimEnd().split("\n").slice(1);
  const before=l.filter(x=>x.startsWith(" ")||x.startsWith("-")).map(x=>x.slice(1)).join("\n");
  const after=l.filter(x=>x.startsWith(" ")||x.startsWith("+")).map(x=>x.slice(1)).join("\n");
  if(before&&patched.includes(before)){
   if(patched.indexOf(before)!==patched.lastIndexOf(before))throw Error("Ambiguous hunk");
   patched=patched.replace(before,after);applied++;
  }
 }
 if(applied!==2||!patched.includes("adressbuchJahrestage"))throw Error("Expected two reconciliation hunks");
 const clone=x=>JSON.parse(JSON.stringify(x));
 const mk=(id,notiz="base")=>({id,uid:"shared",syncKalenderUid:"cal-"+id,typ:"wedding",name:id,datum:"2001-02-03",notiz});
 const base={wahl:{adressbuchUid:"book",kalenderUid:"",kalenderUids:[]},syncEpoch:"fixture",termine:[],aufgaben:[],kontakte:[{id:"c",uid:"contact",notiz:"before"}],jahrestage:[mk("a"),mk("b")],geloescht:{termine:[],aufgaben:[],kontakte:[]}};
 function check(source){
  const results=[];
  for(const name of ["unchanged","edit","delete","insert","reorder","remote-change"]){
   const data=clone(base);data.syncAbgleichBasis=clone(base);
   data.einstellungen={sync:{adressbuchUid:"other",kalenderUid:"new",kalenderUids:["new"]}};
   const p=clone(base);p.transactionId="a".repeat(64);p.syncScope={addressBook:"book",calendarIds:[]};p.kontakte[0].notiz="remote";
   if(name==="edit")data.jahrestage[1].notiz="local";
   if(name==="delete")data.jahrestage.pop();
   if(name==="insert")data.jahrestage.push(mk("c"));
   if(name==="reorder")data.jahrestage.reverse();
   if(name==="remote-change")p.jahrestage[0].notiz="wrong";
   const errors=[],local=clone(data.jahrestage);
   const fn=new Function("DATEN","errors","payload","const _=x=>x, merkeSyncFehler=x=>errors.push(x), kanonischerEntwurf=x=>JSON.stringify(x), istGeburtstagTyp=x=>x===\"birthday\";\n"+source+"\nreturn syncSammlungenAbgleichen(payload);");
   const out=fn(data,errors,p),proof=data.syncAbgleichNachweis;
   const equal=!!out&&JSON.stringify(out.jahrestage)===JSON.stringify(local)&&JSON.stringify(proof?.jahrestage)===JSON.stringify(local);
   results.push({name,accepted:!!out,localAndProof:equal,errors,pass:name==="remote-change"?!out:equal});
  }
  return results;
 }
 return {applied,original:check(src),combinedFrontend:check(patched)};
}
if(typeof module!=="undefined"&&require.main===module){
 const fs=require("node:fs");
 const result=probe(fs.readFileSync(process.argv[2],"utf8"),fs.readFileSync(process.argv[3],"utf8"));
 console.log(JSON.stringify(result,null,2));
 if(result.combinedFrontend.some(x=>!x.pass))process.exitCode=1;
}
