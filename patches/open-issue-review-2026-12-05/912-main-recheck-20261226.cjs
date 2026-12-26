function probe(source) {
  const extract = name => {
    const a=source.indexOf("  function "+name+"("), b=source.indexOf("\n  }",a);
    if(a<0||b<0) throw Error(name);
    return source.slice(a,b+4);
  };
  const src=extract("kanonischerText")+"\n"+extract("mergeNotizen");
  const run=new Function("DATEN","zustand","saubereNotizAnhaenge","saeubereHtml","uid","ersteZeile","textZuHtml","isoHeute","zettel","_",src+"\nreturn mergeNotizen;");
  const results=[];
  for(const [name,existing,incoming,expected] of [
    ["delimiter",[{titel:"a|b",text:"c",anhaenge:[]}],[{titel:"a",text:"b|c"}],1],
    ["exact duplicate",[{titel:"a|b",text:"c",anhaenge:[]}],[{titel:"a|b",text:"c"}],0],
    ["same-batch delimiter",[],[{titel:"a|b",text:"c"},{titel:"a",text:"b|c"}],2],
    ["canonical duplicate",[{titel:"Ä  B",text:"Straße",anhaenge:[]}],[{titel:"a b",text:"strasse"}],0],
    ["different attachment",[{titel:"x",text:"y",anhaenge:[{name:"a",art:"image",daten:"A"}]}],[{titel:"x",text:"y",anhaenge:[{name:"a",art:"image",daten:"B"}]}],1]
  ]) {
    const data={notizen:JSON.parse(JSON.stringify(existing)),notizbuecher:[{id:"b"}]};
    const f=run(data,{notizen:{notizbuchId:"b"}},a=>Array.isArray(a)?a:[],()=>"",()=>String(data.notizen.length),x=>x,x=>x,()=>"2026-12-26",()=>{},x=>x);
    const out=f(incoming,true);
    results.push({name,neu:out.neu,doppelt:out.doppelt,expected,pass:out.neu===expected&&data.notizen.length===existing.length+expected});
  }
  return results;
}

// Probe-Funktion lief in V8 mit direkt abgerufenen GitHub-Quellen; dieser CLI-Wrapper ist zur lokalen Reproduktion vorgesehen.
if(require.main===module) console.log(JSON.stringify(probe(require("node:fs").readFileSync(process.argv[2],"utf8")),null,2));
module.exports=probe;
