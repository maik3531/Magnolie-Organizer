// Execute with Node.js from the review root containing the four predecessor patch files.
const fs=require("node:fs"),cp=require("node:child_process"),assert=require("node:assert/strict");
const bindings=[
  {
    "ref": "ed4e3f9e7e2c378d58f655acab154ca33f57dc80",
    "path": "patches/codereview-holiday-multisource-2026-11-30/product-multisource-860.patch",
    "blob": "f0b5e53b96e6dedf0460465991625e28e3b10978"
  },
  {
    "ref": "734d2778c5caadbfb50b1e5e7ffc447235778ef4",
    "path": "patches/codereview-holiday-multisource-2026-11-30/historical-receipts/historical-receipts-860.patch",
    "blob": "a27e91a9d1bdd1d6dc26bd1e00cd4ab9efa63335"
  },
  {
    "ref": "5dd4674bd4b56e0d605509fe6599d3e82b791e1c",
    "path": "patches/codereview-holiday-msmt-2026-11-30/product-msmt-860.patch",
    "blob": "c82b1cda028e628b49e03859dbc4db94a6264a39"
  },
  {
    "ref": "b4e681dae03d30dc29f3fa413e352d01a02e8b58",
    "path": "patches/codereview-holiday-receipt-roundtrip-2026-11-30/multiple-retrieval-860.patch",
    "blob": "7a859149d19317f10377236c2ffdd2baa3a16cf8"
  }
];
function run(patches){
  const assert=(v,m)=>{if(!v)throw Error(m)};
  const replace=(s,a,b)=>{assert(s.split(a).length===2,"unique fragment missing");return s.replace(a,b)};
  const image=(h,side)=>h.split("\n").slice(1).filter(l=>l[0]===" "||l[0]===side).map(l=>l.slice(1)).join("\n");
  const section=(p,path)=>p.split(/^diff --git /m).find(s=>s.startsWith("a/"+path+" "));
  const hunk=(p,path,key)=>section(p,path).split(/^@@ /m).find(s=>s.includes(key));
  const results=[], diffs=[];
  for(const path of ["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"]){
    const original=hunk(patches[0],path,"function normalisiereFeiertagsQuellenNachweise");
    const historical=hunk(patches[1],path,"Persisted receipts");
    const historyOld=image(historical,"-"), historyNew=image(historical,"+");
    const raw=replace(image(original,"+"),historyOld,historyNew);
    const helpers=raw.slice(raw.indexOf("  function feiertagHerkunft"),raw.indexOf("  function feiertagQuelltyp"));
    const msmt=section(patches[2],path).split("\n").find(l=>l.startsWith("+  const holidaySourceRouting = Object.freeze("));
    const routing=JSON.parse(msmt.slice(msmt.indexOf("Object.freeze(")+14,-2));
    const hLines=historyNew.split("\n");
    const rev=hLines[2], source=hLines[3], body=hLines.slice(4).join("\n");
    const revised=[...hLines.slice(0,2),
      '        typeof item.sourceRevision !== "string") continue;',
      source,
      '      // Native routers emit these two negative receipts without a source revision.',
      '      const noSource = item.sourceId === "" && item.sourceRevision === "" && item.scope === "" && item.status === "unavailable";',
      '      const onlineFailed = item.sourceId === "openholidays" && item.sourceRevision === "" && item.scope === "" && item.status === "failed";',
      '      if (noSource || onlineFailed) {',
      '        if (!land || !targets.has(item.region) && !(onlineFailed && item.art === "public-holiday" && item.region === "")) continue;',
      '        if (aktuell && (noSource ? !rule : !!rule)) continue;',
      '      } else {',
      '        if (!/^[a-f0-9]{64}$/.test(item.sourceRevision)) continue;',
      ...body.split("\n").map(l=>"  "+l),
      '      }'].join("\n");
    assert(rev.includes("a-f0-9")&&source.includes("kalenderQuelle"),"anchor mismatch");
    const newHelpers=replace(helpers,historyNew,revised);
    const displayHunk=hunk(patches[3],path,"quellenAnzeige");
    const displayOld=image(displayHunk,"+");
    const displayNew=replace(displayOld,"(source?.name || proof.sourceId)",'(source?.name || (proof.sourceId === "openholidays" ? "OpenHolidays" : proof.sourceId || _("Unknown source")))');
    const displayCode=s=>s.slice(s.indexOf("    const hinweise = []"))+"\n    }\n    return hinweise;";
    const countries=Object.values(routing.sources).map(s=>({code:s.country,regionen:s.regions.map(r=>[r,r])}));
    function suite(code,display){
      const api=new Function("holidaySourceRouting","LAENDER","feiertagRegionsformGueltig","feiertagRegionen",code+"\nreturn {normalisiereFeiertagsQuellenNachweise,feiertagGepruefteQuelle,kalenderQuelle};")(routing,countries,()=>true,x=>x.regions);
      const n=api.normalisiereFeiertagsQuellenNachweise;
      const render=new Function("feiertagsJahre","ferienJahre","o","kalenderQuelle","normalisiereFeiertagsQuellenNachweise","_",displayCode(display));
      const records=[];
      const t=(name,got,expected)=>records.push({name,pass:JSON.stringify(got)===JSON.stringify(expected),got,expected});
      for(const [id,s] of Object.entries(routing.sources)){
        const year=s.years[0], region=s.regions[0], next=Math.max(...s.years)+1;
        const q={land:s.country,region,alleRegionen:false,jahre:[year,next],ferien:true};
        const positive={country:s.country,region,year,art:s.art,sourceId:id,sourceRevision:s.revision,status:"verified",scope:s.scope};
        const missing={...positive,year:next,sourceId:"",sourceRevision:"",scope:"",status:"unavailable"};
        const failed={...positive,art:"public-holiday",sourceId:"openholidays",sourceRevision:"",scope:"",status:"failed"};
        const check=(name,rows,expected,a=q,now=true)=>t(id+" "+name,n(rows,a,now).length,expected);
        check("no source/current",[missing],1);
        check("no source/history",[missing],1,q,false);
        check("online failed/current",[failed],1);
        check("online failed/history",[failed],1,q,false);
        check("online national public failure",[{...failed,region:""}],1);
        check("foreign target",[{...missing,region:"XX-XX"}],0);
        check("wrong year",[{...missing,year:next+1}],0);
        check("wrong country",[{...failed,country:"XX"}],0);
        check("school disabled",[missing],0,{...q,ferien:false});
        check("empty revision verified",[{...missing,status:"verified"}],0);
        check("online verified",[{...failed,status:"verified"}],0);
        check("invented provider",[{...failed,sourceId:"other"}],0);
        check("nonempty scope",[{...missing,scope:"invented"}],0);
        check("wrong policy",[{...missing,art:"public-holiday"}],0);
        check("managed online failure",[{...failed,art:s.art}],0);
        check("positive current",[positive],1);
        check("positive history",[positive],1,q,false);
        check("stale current",[{...positive,sourceRevision:"0".repeat(64)}],0);
        check("stale history",[{...positive,sourceRevision:"0".repeat(64)}],1,q,false);
        check("named unavailable",[{...positive,status:"unavailable"}],1);
        check("dedup mixed",[positive,missing,missing,failed,failed],3);
        const row={...positive,sourceRecordId:"test-record",sourceScope:s.scope,regions:[region],von:`${year}-01-01`,bis:`${year}-01-02`};
        t(id+" positive authority",!!api.feiertagGepruefteQuelle(row,s.art,n([positive],q,true),q,[year]),true);
        t(id+" negative cannot authorize",!!api.feiertagGepruefteQuelle(row,s.art,n([missing,failed],q,true),q,[year]),false);
        t(id+" negative named cannot authorize",!!api.feiertagGepruefteQuelle(row,s.art,n([{...positive,status:"unavailable"}],q,true),q,[year]),false);
        const stored=n([missing,failed,positive],q,true);
        const maps=new Map([[year,{...q,quellen:stored}],[next,{...q,quellen:stored}]]);
        const hints=render(maps,maps,q,api.kalenderQuelle,n,x=>x);
        t(id+" readable missing",hints.includes(`Source: Unknown source · Unavailable (${next})`),true);
        t(id+" readable online failure",hints.includes(`Source: OpenHolidays · Unavailable (${year})`),true);
        t(id+" positive not shown as failure",hints.some(x=>x.includes(s.name)),false);
      }
      return records;
    }
    const before=suite(helpers,displayOld), after=suite(newHelpers,displayNew);
    assert(after.every(x=>x.pass),"candidate failed "+JSON.stringify(after.filter(x=>!x.pass)));
    const nStart=Number(historical.match(/^\-\d+,\d+ \+(\d+)/)[1]);
    const dStart=Number(displayHunk.match(/^\-\d+,\d+ \+(\d+)/)[1]);
    const delta=revised.split("\n").length-hLines.length;
    const contextSuffix=helpers.slice(helpers.indexOf(historyNew)+historyNew.length).split("\n").slice(1,4);
    const commonPrefix=hLines.slice(0,2);
    const unchangedSuffix=contextSuffix;
    const emit=(start,newStart,oldLines,newLines,prefix,suffix)=>"@@ -"+start+","+oldLines.length+" +"+newStart+","+newLines.length+" @@\n"+prefix.map(x=>" "+x).join("\n")+"\n"+oldLines.slice(prefix.length,oldLines.length-suffix.length).map(x=>"-"+x).join("\n")+"\n"+newLines.slice(prefix.length,newLines.length-suffix.length).map(x=>"+"+x).join("\n")+"\n"+suffix.map(x=>" "+x).join("\n")+"\n";
    const a=emit(nStart,nStart,[...hLines,...unchangedSuffix],[...revised.split("\n"),...unchangedSuffix],commonPrefix,unchangedSuffix);
    const dLines=displayOld.split("\n"), idx=dLines.findIndex(l=>l.includes("const text ="));
    const b=emit(dStart+idx-2,dStart+idx-2+delta,dLines.slice(idx-2,idx+3),displayNew.split("\n").slice(idx-2,idx+3),dLines.slice(idx-2,idx),dLines.slice(idx+1,idx+3));
    const patch="diff --git a/"+path+" b/"+path+"\n--- a/"+path+"\n+++ b/"+path+"\n"+a+b;
    const replay=(s,h,from,to)=>replace(s,image(h,from),image(h,to));
    const hh=patch.split(/^@@ /m).slice(1);
    assert(replay(helpers,hh[0],"-","+")===newHelpers,"normalizer forward");
    assert(replay(newHelpers,hh[0],"+","-")===helpers,"normalizer reverse");
    assert(replay(displayOld,hh[1],"-","+")===displayNew,"display forward");
    assert(replay(displayNew,hh[1],"+","-")===displayOld,"display reverse");
    results.push({path,before,after,forwardReverseHunks:4});
    diffs.push(patch);
  }
  return {results,patch:diffs.join("")};
}
const patches=bindings.map(b=>{const bytes=fs.readFileSync(b.path);assert.equal(cp.execFileSync("git",["hash-object","--stdin"],{input:bytes,encoding:"utf8"}).trim(),b.blob);return bytes.toString("utf8");});
const result=run(patches);assert.equal(result.patch,fs.readFileSync(__dirname+"/negative-source-receipts-860.patch","utf8"));console.log(JSON.stringify(result.results,null,2));
