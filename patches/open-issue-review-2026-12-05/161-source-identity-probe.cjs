// #161 diagnostic; not a product importer or scheduler test.
// Usage: node 161-source-identity-probe.cjs <anwendung.js> <openholidays-schulferien-bw-2026.ics>
"use strict";
function probe(source,fixture) {
  function sliceBetween(a,b){const start=source.indexOf(a),end=source.indexOf(b,start);if(start<0||end<=start)throw Error("missing original block: "+a);return source.slice(start,end);}
  const block=sliceBetween("  const FERIEN_ARTEN = new Set([","  function ferienSchluessel(")+sliceBetween("  function ferienSchluessel(","\n  }\n")+"\n  }";
  const helpers=["ausISO","isoVon","gueltigesISO"].map(n=>sliceBetween("  function "+n+"(", "\n  }\n")+"\n  }").join("\n");
  const actual=new Function("LAENDER","_","pad2", "let _ferienRegionsAliase=null,_ferienRegionsAliasTeile=null;\n"+helpers+"\n"+block+"\nreturn {istSynchronisierteFerien,ferienAusTermin,ferienSchluessel};")([{code:"DE",name:"Germany",regionen:[["DE-BW","Baden-Württemberg"],["DE-SN","Saxony"]]}],s=>s,n=>String(n).padStart(2,"0"));
  const events=[...fixture.matchAll(/BEGIN:VEVENT\r?\n([\s\S]*?)END:VEVENT/g)].map(([,s])=>{
    const f={};for(const l of s.trim().split(/\r?\n/)){const p=l.indexOf(":");if(p>=0)f[l.slice(0,p).split(";")[0]]=l.slice(p+1);}
    const iso=v=>v.slice(0,4)+"-"+v.slice(4,6)+"-"+v.slice(6,8);
    const end=new Date(iso(f.DTEND)+"T00:00:00Z");end.setUTCDate(end.getUTCDate()-1);
    return {id:f.UID,uid:f.UID,titel:f.SUMMARY,kategorien:f.CATEGORIES,datum:iso(f.DTSTART),endDatum:end.toISOString().slice(0,10),zeit:"",endZeit:"",sync:true,syncKalenderUid:"fixture-calendar"};
  });
  const result={count:events.length,school:events.filter(e=>e.kategorien==="School").length,rows:events.map(e=>({title:e.titel,start:e.datum,end:e.endDatum,syncClassified:actual.istSynchronisierteFerien(e),fileClassified:actual.istSynchronisierteFerien({...e,sync:false})}))};
  const real=events.find(e=>e.titel.startsWith("Sommerferien"));
  const own={...real,id:"private",uid:"private",kategorien:"Personal",syncKalenderUid:"personal-calendar"};
  const otherRegion={...real,id:"other",uid:"other",titel:"Sommerferien (SN)",syncKalenderUid:"other-region"};
  result.privateSameTitleClassified=actual.istSynchronisierteFerien(own);
  result.privateTimedClassified=actual.istSynchronisierteFerien({...own,zeit:"09:00"});
  result.privateWithSchoolCategoryClassified=actual.istSynchronisierteFerien({...own,kategorien:"School"});
  result.distinctSourceRegionSameDisplayKey=actual.ferienSchluessel(actual.ferienAusTermin(real))===actual.ferienSchluessel(actual.ferienAusTermin(otherRegion));
  result.checks=[result.count===7,result.school===7,result.rows.filter(e=>e.syncClassified).length===6,result.rows.filter(e=>e.fileClassified).length===0,result.rows.find(e=>e.title.startsWith("Reformationsfest"))?.syncClassified===false,result.privateSameTitleClassified===true,result.privateTimedClassified===false,result.privateWithSchoolCategoryClassified===true,result.distinctSourceRegionSameDisplayKey===true];
  if(result.checks.some(v=>!v))throw Error("unexpected original behavior "+JSON.stringify(result));
  return result;
}
if(require.main===module){const fs=require("node:fs");const [source,fixture]=process.argv.slice(2);if(!source||!fixture)throw Error("source and fixture required");console.log(JSON.stringify(probe(fs.readFileSync(source,"utf8"),fs.readFileSync(fixture,"utf8")),null,2));}
module.exports=probe;
